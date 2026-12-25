#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""学食 iMac 6台用・LAN内同期サーバ (標準ライブラリのみ、Python 2.7 / 3.x 両対応)。

役割:
  - 展示ページ (index.html) を http://<このMacのIP>:8000/ で配信する
  - /time でサーバ時刻 (epoch ms) を返し、各台のブラウザが
    自分の時計のズレを測って補正できるようにする
  - /sense でインタラクティブモード用に各台のセンサー数値
    (動き量・重心・音量・拍手カウンタ) を受け取り (POST)、
    全台分をまとめて返す (GET)。値はメモリ上だけに保持し、
    ディスクには一切記録しない。数値以外は扱わない。
  - /control でリモコンパネル (control.html) を配信し、POST で
    「展示の強制切替」「インタラクティブの強制開始/終了」
    「表示メッセージの登録」を受け付ける。現在の上書き状態と
    登録メッセージは /state で全台に配る (クライアントは約1秒
    ごとに取得し、サーバ時刻のアンカーから表示を再構成する)。
    上書き状態はメモリ上のみ (再起動で自動運用に戻る)。
    登録メッセージだけは messages.json に永続化する
    (msg.reset で全件消去して空のまま永続化できる)。
  - パネルの隠し機能として「ダイスのお遊び」も受け付ける
    (dice.on / dice.off / dice.roll / dice.faces / dice.reset /
    dice.history.clear)。出目はこの
    サーバが決めて /state で配るので全台で必ず一致する。
    文字セットは台 (1〜5 台目) ごとに持ち、台別に設定できる
    (dice.faces の panel に "all" を指定すると同じ 6 面を 5 台
    全てにコピーする)。各面は 1 文字で、複合絵文字 (異体字
    セレクタ・肌色修飾・国旗・ZWJ 結合・キーキャップ) も可。
    文字セットと出目の履歴は dice.json に永続化する。
  - 周期演出シーケンサー: 台ごとのシーケンスとスケール選択
    (120 BPM、1 ステップ 0.5 秒、ループ長 2〜16) を seq.json に
    永続化し、/state で配る。音程はスケールの度数で保持する。
    保存・リセット・強制再読み込みでは再読み込みカウンタを進め、
    各クライアントにページの再読み込みを促す。
  - /clientlog で各台のページからエラー・ウォッチドッグ発動・
    起動の記録とハートビートを受け付ける (白画面フリーズ対策)。
    記録は client.log にサーバ時刻付き JSON Lines で追記し
    (2MB で client.log.1 へローテーション)、ハートビートは
    メモリ上の最終受信だけを保持して /state で配る (リモコンの
    台別生存表示用)。ハートビートにはマイク HP・生レベル・拍手
    検出回数・マイク状態の診断項目も含め、別台検出か自台マイク
    停止かをリモコンで切り分けられるようにする。client.log は
    キット zip に含めない。
    LAN 内利用前提で認証は付けていない (README 参照)。

使い方 (左端の iMac で):
    python sync-server.py      # Python 2.7 でも可
    python3 sync-server.py     # Python 3 でも可
常駐は install-server.sh が入れる LaunchAgent 経由が正規ルート。
これは手動テスト用。

注意: ページもこのサーバ (http) から配信する前提。https のページから
http の /time は mixed-content 規制で読めないため、LAN 同期を使う
場合は Space の公開リンクではなく、このサーバ配信に切り替える。
"""
from __future__ import print_function

import json
from collections import deque
import math
import os
import random
import sys
import threading
import time

try:
    # Python 3
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    PY3 = True
except ImportError:
    # Python 2.7 (Catalina 標準の /usr/bin/python)
    from SimpleHTTPServer import SimpleHTTPRequestHandler
    from BaseHTTPServer import HTTPServer
    from SocketServer import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

    PY3 = False

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8000

try:
    str_types = basestring  # noqa: F821  (Python 2: json は unicode を返す)
    int_types = (int, long)  # noqa: F821  (Python 2: epoch ms は long になる)
except NameError:
    str_types = str
    int_types = (int,)


def _log(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


# ---------- /sense の共有ストア (メモリ上のみ、記録しない) ----------
SENSE = {}            # panel (int) -> (受信時刻 ms, 値 dict)
SENSE_LOCK = threading.Lock()
SENSE_STALE_MS = 10000  # これより古い値は GET で返さない


def _is_number(v):
    return isinstance(v, int_types + (float,)) and not isinstance(v, bool)


def _clamp01(v):
    v = float(v)
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


# ---------- リモコン (/control / /state) の共有ストア ----------
# 上書き状態 (override) はメモリ上のみ。再起動すれば自動運用に戻る。
#   exhibit: {"mode": "auto"|"force", "edition": "A"|"B"|None,
#             "scene": 0..2|None, "anchor": 発効したサーバ時刻 ms,
#             "prev": 直前の force の {edition, scene, anchor} | None,
#             "seq": コマンド受理ごとの連番}
#     prev は切替直後のクロスフェード (約4秒) のためだけに使う。
#   inter:   {"mode": "auto"|"on"|"off", "anchor": サーバ時刻 ms, "seq": 連番}
#     "off" は anchor を含むスケジュール枠だけを抑止する (クライアント側で判定)。
#   dice:    {"mode": "off"|"on", "anchor": 最後に振ったサーバ時刻 ms,
#             "result": [出目の面インデックス x5] | None, "seq": 連番}
#     出目はサーバが決める。クライアントは anchor から回転演出を
#     再構成し、anchor + 2.5 秒で result に一斉に止まる。
CTL_LOCK = threading.Lock()
CTL = {
    "exhibit": {"mode": "auto", "edition": None, "scene": None,
                "anchor": 0, "prev": None, "seq": 0},
    "inter": {"mode": "auto", "anchor": 0, "seq": 0},
    "dice": {"mode": "off", "anchor": 0, "result": None, "seq": 0},
}

# ---------- 表示メッセージ (messages.json に永続化) ----------
MSG_FILE = os.path.join(HERE, "messages.json")
MSG_MAX_ITEMS = 30
MSG_MAX_LEN = 60
MSG_LOCK = threading.Lock()
MSGS = {"nextId": 1, "items": []}   # items: [{"id": int, "text": str}]


def _msg_save():
    tmp = MSG_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(json.dumps(MSGS, ensure_ascii=False).encode("utf-8"))
    os.rename(tmp, MSG_FILE)


def _msg_load():
    global MSGS
    try:
        with open(MSG_FILE, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        items = []
        for it in data.get("items", []):
            text = it.get("text")
            mid = it.get("id")
            if isinstance(text, str_types) and text and isinstance(mid, int_types):
                items.append({"id": mid, "text": text[:MSG_MAX_LEN]})
        nxt = data.get("nextId")
        if not isinstance(nxt, int_types) or nxt < 1:
            nxt = (max([i["id"] for i in items]) + 1) if items else 1
        MSGS = {"nextId": nxt, "items": items[:MSG_MAX_ITEMS]}
    except Exception:
        MSGS = {"nextId": 1, "items": []}


# ---------- ダイス (隠し機能。dice.json に永続化) ----------
# 文字セットは台 (1〜5 台目) ごとに持ち、各台が自分の 6 面セット
# (出目 1〜6 に対応する 1 文字ずつ) で表示する。履歴も保持する。
# デフォルトは難しい方の漢数字 (大字) 壱・弐・参・肆・伍・陸。
# 旧形式 (全台共通 1 セットの "faces") の dice.json があれば、
# 読み込み時にそのセットを全台の初期値として移行する。
DICE_FILE = os.path.join(HERE, "dice.json")
DICE_DEFAULT_FACES = [u"壱", u"弐", u"参", u"肆", u"伍", u"陸"]
DICE_PANELS = (1, 2, 3, 4, 5)   # 文字を持つ台 (6 台目は履歴表示専用)
DICE_HISTORY_MAX = 50     # サーバ側に保持する履歴の上限
DICE_HISTORY_SEND = 10    # /state で配る履歴 (6台目の表示用)
DICE_LOCK = threading.Lock()
_RNG = random.SystemRandom()


def _default_panels():
    return dict((p, list(DICE_DEFAULT_FACES)) for p in DICE_PANELS)


# ダイスの 1 面は「1 文字」。ただし絵文字は異体字セレクタ (❄️)・
# 肌色修飾 (👍🏽)・国旗 (地域指示子ペア 🇯🇵)・ZWJ 結合 (👨‍👩‍👧)・
# キーキャップ (1️⃣) のように複数コードポイントで 1 グリフになる。
# 標準ライブラリに書記素クラスタ分割がないため、妥当な近似で判定
# する: 「基底文字 + 修飾 (異体字セレクタ / 肌色修飾 / キーキャップ /
# 結合記号 / タグ文字)」または「地域指示子ペア」を、ZWJ で連結した
# 列だけを許可する。「ab」「あい」のような通常の複数文字は拒否する。
# Python 2.7 の狭いビルドでは非 BMP 文字がサロゲートペアとして現れる
# ため、まずコードポイント列へ正規化してから判定する。
_FACE_MAX_CPS = 16
_FACE_ZWJ = 0x200D


def _face_code_points(s):
    cps = []
    i = 0
    n = len(s)
    while i < n:
        o = ord(s[i])
        if 0xD800 <= o <= 0xDBFF and i + 1 < n:
            o2 = ord(s[i + 1])
            if 0xDC00 <= o2 <= 0xDFFF:
                cps.append(0x10000 + ((o - 0xD800) << 10) + (o2 - 0xDC00))
                i += 2
                continue
        cps.append(o)
        i += 1
    return cps


def _is_face_modifier(cp):
    return (cp == 0x20E3 or                     # キーキャップ
            0xFE00 <= cp <= 0xFE0F or           # 異体字セレクタ (FE0F 含む)
            0x1F3FB <= cp <= 0x1F3FF or         # 肌色修飾
            0x0300 <= cp <= 0x036F or           # 結合記号 (é 等)
            0x1AB0 <= cp <= 0x1AFF or
            0x1DC0 <= cp <= 0x1DFF or
            0x20D0 <= cp <= 0x20FF or           # 結合記号 (20E3 含む)
            0xFE20 <= cp <= 0xFE2F or
            0xE0020 <= cp <= 0xE007F or         # タグ文字 (サブ国旗)
            0xE0100 <= cp <= 0xE01EF)           # 異体字セレクタ追加面


def _valid_face(x):
    """ダイスの 1 面として妥当か (1 書記素クラスタ相当の近似)。"""
    if not isinstance(x, str_types):
        return False
    cps = _face_code_points(x)
    if not cps or len(cps) > _FACE_MAX_CPS:
        return False
    i = 0
    n = len(cps)
    while True:
        # --- 1 要素: 地域指示子ペア (国旗) か、基底文字 + 修飾列 ---
        cp = cps[i]
        if 0x1F1E6 <= cp <= 0x1F1FF:
            # 地域指示子はペアでのみ許可 (単独・3 個以上は拒否)
            if i + 1 >= n or not (0x1F1E6 <= cps[i + 1] <= 0x1F1FF):
                return False
            i += 2
        else:
            # 基底文字: 制御文字・空白・孤立サロゲート・修飾・ZWJ は不可
            if (cp < 0x21 or cp == 0x7F or 0xD800 <= cp <= 0xDFFF or
                    cp == _FACE_ZWJ or _is_face_modifier(cp)):
                return False
            i += 1
            while i < n and _is_face_modifier(cps[i]):
                i += 1
        if i >= n:
            return True
        # 要素の連結は ZWJ のみ (直後にもう 1 要素が必要)
        if cps[i] != _FACE_ZWJ or i + 1 >= n:
            return False
        i += 1


def _valid_faces(faces):
    return (isinstance(faces, list) and len(faces) == 6 and
            all(_valid_face(x) for x in faces))


DICE = {"panels": _default_panels(), "history": []}  # history: 新しい順


def _dice_save():
    tmp = DICE_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(json.dumps(DICE, ensure_ascii=False).encode("utf-8"))
    os.rename(tmp, DICE_FILE)


def _dice_load():
    global DICE
    try:
        with open(DICE_FILE, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        panels = _default_panels()
        raw = data.get("panels")
        if isinstance(raw, dict):
            for p in DICE_PANELS:
                faces = raw.get(str(p))
                if _valid_faces(faces):
                    panels[p] = list(faces)
        elif _valid_faces(data.get("faces")):
            # 旧形式 (全台共通 1 セット) からの移行: 全台の初期値にする
            for p in DICE_PANELS:
                panels[p] = list(data["faces"])
        history = []
        for h in data.get("history", []):
            at = h.get("at")
            text = h.get("text")
            idx = h.get("idx")
            if isinstance(at, int_types) and isinstance(text, str_types) and \
                    isinstance(idx, list) and len(idx) == 5 and \
                    all(isinstance(i, int_types) and 0 <= i <= 5 for i in idx):
                history.append({"at": at, "idx": list(idx), "text": text})
        DICE = {"panels": panels, "history": history[:DICE_HISTORY_MAX]}
    except Exception:
        DICE = {"panels": _default_panels(), "history": []}


def _dice_roll(now):
    """出目を決めて CTL と履歴を更新する (CTL_LOCK / DICE_LOCK 取得済み前提)。
    dice.on の初回表示も「1 回振る」として扱い、履歴に残す。"""
    result = [_RNG.randint(0, 5) for _ in range(5)]
    # 履歴の文字列は「その台の面セット」でロール時点に組み立てる。
    # 後から面を書き換えても、履歴の文字列は変わらない。
    text = u"".join(DICE["panels"][p + 1][result[p]] for p in range(5))
    DICE["history"].insert(0, {"at": now, "idx": list(result), "text": text})
    del DICE["history"][DICE_HISTORY_MAX:]
    _dice_save()
    d = CTL["dice"]
    CTL["dice"] = {"mode": "on", "anchor": now, "result": list(result),
                   "seq": d["seq"] + 1}


# ---------- シーケンサー (seq.json に永続化) ----------
# 台ごとの周期演出シーケンス。1 ステップ = 0.5 秒 (120 BPM)、
# ループ長は台ごとに 2〜16 ステップ。各ステップは休符 (None) か
# {"pitch": 度数インデックス 0〜5, "accent": "strong"|"medium"|"weak",
#  "timbre": "front"|"back"} (表音色 / 裏音色。位置によらず選べる)。
# 台データには scale (スケール ID) も持つ。スケールは全て C を根音と
# する 5 音 + 上オクターブで、pitch はスケールの度数として保持する。
# スケールを切り替えると同じ度数が新しいスケールの音程に読み替え
# られ、旋律の形を保ったまま雰囲気が変わる。デフォルトは
# C メジャーペンタトニック。旧形式 (pitch が音程名、scale 無し) の
# seq.json も読み込めるよう、検証時に度数へ移行する。
# デフォルトは従来の拍子パターンの表拍を奇数ステップ (1,3,5...) に
# 置き、従来の裏拍は「弱 + 裏音色」として直前の表拍の次の偶数
# ステップへ 0.5 秒寄せて置く (偶数ステップが裏拍)。ループ長と
# 周期は従来どおりで、表拍のタイミングは変わらない。
# 再読み込みカウンタ (reload) も一緒に永続化する。保存・リセット・
# 強制再読み込みのたびに +1 し、各クライアントはカウンタの変化を
# 見てページを再読み込みする (初回取得時は記録のみ)。
SEQ_FILE = os.path.join(HERE, "seq.json")
SEQ_PITCHES = ("C6", "D6", "E6", "G6", "A6", "C7")  # 旧形式の移行用
SEQ_SCALES = ("major_pentatonic", "minor_pentatonic", "yonabuki_minor",
              "miyako_bushi", "ryukyu", "mixolydian_pentatonic")
SEQ_DEFAULT_SCALE = "major_pentatonic"
SEQ_ACCENTS = ("strong", "medium", "weak")
SEQ_TIMBRES = ("front", "back")
SEQ_PANELS = (1, 2, 3, 4, 5, 6)
# 従来パターン (拍単位): 2=強, 1=中, 0=弱, 3=裏 (弱+裏音色に変換)
SEQ_DEFAULT_BEATS = [
    [2, 3],
    [2, 0, 3],
    [2, 3, 1, 3],
    [2, 3, 1, 0, 0],
    [2, 3, 0, 1, 3, 0],
    [2, 3, 0, 3, 1, 0, 0],
]
SEQ_LOCK = threading.Lock()


def _seq_default_panel(panel):
    beats = SEQ_DEFAULT_BEATS[panel - 1]
    steps = [None] * (len(beats) * 2)
    for i, acc in enumerate(beats):
        if acc == 3:
            # 裏拍: 直前の表拍の次の偶数ステップ (0 始まりで奇数添字)
            steps[i * 2 - 1] = {"pitch": panel - 1,
                                "accent": "weak", "timbre": "back"}
        else:
            accent = "strong" if acc == 2 else "medium" if acc == 1 else "weak"
            steps[i * 2] = {"pitch": panel - 1,
                            "accent": accent, "timbre": "front"}
    return {"length": len(steps), "steps": steps, "scale": SEQ_DEFAULT_SCALE}


def _seq_defaults():
    return dict((p, _seq_default_panel(p)) for p in SEQ_PANELS)


def _valid_seq_panel(obj):
    """シーケンス 1 台分を検証し、正規化した dict を返す。不正は None。"""
    if not isinstance(obj, dict):
        return None
    length = obj.get("length")
    steps = obj.get("steps")
    scale = obj.get("scale", SEQ_DEFAULT_SCALE)
    if not isinstance(length, int_types) or isinstance(length, bool) \
            or length < 2 or length > 16:
        return None
    if scale not in SEQ_SCALES:
        return None
    if not isinstance(steps, list) or len(steps) != length:
        return None
    out = []
    for st in steps:
        if st is None:
            out.append(None)
            continue
        if not isinstance(st, dict):
            return None
        pitch = st.get("pitch")
        accent = st.get("accent")
        timbre = st.get("timbre")
        # pitch は度数インデックス 0〜5。旧形式の音程名も受けて移行する
        if isinstance(pitch, int_types) and not isinstance(pitch, bool) \
                and 0 <= pitch <= 5:
            degree = int(pitch)
        elif pitch in SEQ_PITCHES:
            degree = SEQ_PITCHES.index(pitch)
        else:
            return None
        if accent not in SEQ_ACCENTS or timbre not in SEQ_TIMBRES:
            return None
        out.append({"pitch": degree, "accent": accent, "timbre": timbre})
    return {"length": length, "steps": out, "scale": scale}


def _seq_copy_panel(obj):
    return {"length": obj["length"],
            "steps": [dict(s) if s is not None else None
                      for s in obj["steps"]],
            "scale": obj.get("scale", SEQ_DEFAULT_SCALE)}


SEQ = {"panels": _seq_defaults(), "reload": 0}


def _seq_save():
    data = {"panels": dict((str(p), SEQ["panels"][p]) for p in SEQ_PANELS),
            "reload": SEQ["reload"]}
    tmp = SEQ_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(json.dumps(data, ensure_ascii=True).encode("utf-8"))
    os.rename(tmp, SEQ_FILE)


def _seq_load():
    global SEQ
    panels = _seq_defaults()
    reload_n = 0
    try:
        with open(SEQ_FILE, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        raw = data.get("panels")
        if isinstance(raw, dict):
            for p in SEQ_PANELS:
                v = _valid_seq_panel(raw.get(str(p)))
                if v is not None:
                    panels[p] = v
        rn = data.get("reload")
        if isinstance(rn, int_types) and not isinstance(rn, bool) and rn >= 0:
            reload_n = rn
    except Exception:
        pass
    SEQ = {"panels": panels, "reload": reload_n}


# ---------- クライアントログ / 生存確認 (/clientlog) ----------
# 白画面フリーズ (2026-12-09 / 12-14、全台同時・サーバ正常・
# リロードで復旧、原因不明) の再発に備え、各台のページが未捕捉
# エラー・ウォッチドッグ発動・起動をここへ送る。記録は client.log
# にサーバ時刻付き JSON Lines で追記する。ハートビート (約10秒
# ごと) はファイルには書かず、メモリ上の最終受信時刻・モード・
# バージョンとマイク診断 (HP・ロックアウト・生レベル・拍手検出
# 回数・マイク状態) を保持して /state で配り、リモコンで台ごとの
# 生存状態を表示する。client.log は messages.json 等と同じく
# サーバ機側で生成されるファイルで、キット zip には含めない。
CLIENT_LOG_FILE = os.path.join(HERE, "client.log")
CLIENT_LOG_MAX_BYTES = 2 * 1024 * 1024   # 超えたら client.log.1 へ回す
# Browser observations and external recovery reports must never refresh each other.
WATCHDOG_EPOCH = int(time.time()*1000)
WATCHDOGS = {}
WATCHDOG_EVENTS = ("watching", "disabled", "outside", "grace", "reload",
                   "reload-failed", "restart", "restart-failed", "recovered", "limited", "uninstalled")
CLIENT_LOG_TYPES = ("boot", "error", "watchdog", "watchdog-suppressed")
CLIENT_BODY_MAX = 16384                  # POST 本文の上限 (バイト)
CLIENT_LOCK = threading.Lock()
CLIENTS = {}        # panel (int) -> {"at", "mode", "version", "errors", 診断項目...}
CLIENT_LOGS = []    # 直近の記録 (新しい順、メモリ上のみ)
CLIENT_LOGS_KEEP = 30
CLIENT_LOGS_SEND = 8    # /state で配る件数


def _clean_text(v, max_len):
    """文字列を検証し、制御文字 (改行含む) を空白に置換して切り詰める。
    文字列でなければ None。1 レコード 1 行を守るためのサニタイズ。"""
    if not isinstance(v, str_types):
        return None
    out = []
    for ch in v[:max_len * 2]:
        o = ord(ch)
        if o < 0x20 or o == 0x7F:
            out.append(u" ")
        else:
            out.append(ch)
    return u"".join(out)[:max_len]


def _client_log_append(rec):
    """client.log へ 1 行追記する (CLIENT_LOCK 取得済み前提)。
    上限を超えていたら先に client.log.1 へローテーションする。
    記録の失敗でクライアントを止めないよう、例外は握りつぶす。"""
    try:
        try:
            if os.path.getsize(CLIENT_LOG_FILE) > CLIENT_LOG_MAX_BYTES:
                os.rename(CLIENT_LOG_FILE, CLIENT_LOG_FILE + ".1")
        except Exception:
            pass
        line = json.dumps(rec, ensure_ascii=False).encode("utf-8") + b"\n"
        with open(CLIENT_LOG_FILE, "ab") as f:
            f.write(line)
    except Exception:
        pass


CLIENT_DIAG_KEYS = ("micHp", "micHpLocked", "micLevel", "clapCount",
                    "clapOnlyCount", "clapGuardCount",
                    "clapRefractoryCount", "clapRiseCount",
                    "clapFlatCount", "thumpCount", "micStatus")


def _client_diagnostics(data):
    """ハートビートのマイク診断項目を検証して返す。

    旧クライアント互換のため項目が無ければ空 dict。項目がある場合は
    型・範囲を厳格に確認し、不正なら ValueError (→ 400)。HP は消費で
    マイナスに入るため下限を許すが、異常な巨大値は受け付けない。
    """
    diag = {}
    if "micHp" in data:
        v = data.get("micHp")
        if not _is_number(v) or v != v or v in (float("inf"), float("-inf")) \
                or v < -100 or v > 100:
            raise ValueError("bad micHp")
        diag["micHp"] = float(v)
    if "micHpLocked" in data:
        v = data.get("micHpLocked")
        if not isinstance(v, bool):
            raise ValueError("bad micHpLocked")
        diag["micHpLocked"] = v
    if "micLevel" in data:
        v = data.get("micLevel")
        if not _is_number(v) or v != v or v in (float("inf"), float("-inf")) \
                or v < 0 or v > 1:
            raise ValueError("bad micLevel")
        diag["micLevel"] = float(v)
    for key in ("clapCount", "clapOnlyCount", "clapGuardCount",
                "clapRefractoryCount", "clapRiseCount",
                "clapFlatCount", "thumpCount"):
        if key in data:
            v = data.get(key)
            if not isinstance(v, int_types) or isinstance(v, bool) \
                    or v < 0 or v > 1000000000:
                raise ValueError("bad " + key)
            diag[key] = int(v)
    if "micStatus" in data:
        v = _clean_text(data.get("micStatus"), 96)
        if not v:
            raise ValueError("bad micStatus")
        diag["micStatus"] = v
    return diag


def external_watchdog_store(data):
    panel, event = data.get("panel"), data.get("event")
    delay, attempts = data.get("staleSeconds"), data.get("restarts")
    if (type(panel) is not int or not 1 <= panel <= 6 or event not in WATCHDOG_EVENTS
            or type(delay) is not int or not 0 <= delay <= 86400
            or type(attempts) is not int or not 0 <= attempts <= 3):
        raise ValueError("bad watchdog report")
    now = int(time.time()*1000)
    with CLIENT_LOCK:
        key = str(panel)
        info = WATCHDOGS.get(key, {})
        previous = info.get("event")
        info.update(at=now, event=event, staleSeconds=delay, restarts=attempts)
        WATCHDOGS[key] = info
        if event in ("watching", "disabled", "outside", "grace") or (
                event == "limited" and previous == event):
            return
        rec = dict(at=now, type="external-watchdog", panel=panel, event=event,
                   staleSeconds=delay, restarts=attempts, reason="%s (%ds)" % (event, delay))
        info["lastEvent"] = rec
        CLIENT_LOGS.insert(0, rec)
        del CLIENT_LOGS[CLIENT_LOGS_KEEP:]
        _client_log_append(rec)


def client_log_store(data):
    """POST /clientlog を適用する。不正な内容は ValueError (→ 400)。
    ハートビートは最終受信の更新のみで、ファイルには書かない。"""
    typ = data.get("type")
    if typ == "external-watchdog":
        return external_watchdog_store(data)
    if typ != "heartbeat" and typ not in CLIENT_LOG_TYPES:
        raise ValueError("bad type")
    panel = data.get("panel")
    if not isinstance(panel, int_types) or isinstance(panel, bool) \
            or panel < 0 or panel > 6:
        raise ValueError("bad panel")
    now = int(time.time() * 1000)
    mode = _clean_text(data.get("mode"), 64)
    version = _clean_text(data.get("version"), 32)
    errors = data.get("errors")
    errors = int(errors) if _is_number(errors) and errors >= 0 else None
    diag = _client_diagnostics(data) if typ == "heartbeat" else {}
    with CLIENT_LOCK:
        # どの種別の受信でも、その台の最終受信として数える
        info = CLIENTS.get(panel, {})
        info["at"] = now
        if mode:
            info["mode"] = mode
        if version:
            info["version"] = version
        if errors is not None:
            info["errors"] = errors
        if typ == "heartbeat":
            info["heartbeatAt"] = now
            # 旧クライアントへ戻った場合に古い診断値を残さない。
            # 今回のハートビートに無い診断項目は消す
            for key in CLIENT_DIAG_KEYS:
                if key not in diag:
                    info.pop(key, None)
            info.update(diag)
        CLIENTS[panel] = info
        if typ == "heartbeat":
            return
        rec = {"at": now, "panel": panel, "type": typ}
        if mode:
            rec["mode"] = mode
        if version:
            rec["version"] = version
        for key, max_len in (("message", 500), ("source", 300),
                             ("stack", 2000), ("reason", 200)):
            v = _clean_text(data.get(key), max_len)
            if v:
                rec[key] = v
        for key in ("line", "col", "repeat", "uptime", "clientAt"):
            v = data.get(key)
            if _is_number(v):
                rec[key] = int(v)
        if errors is not None:
            rec["errors"] = errors
        CLIENT_LOGS.insert(0, rec)
        del CLIENT_LOGS[CLIENT_LOGS_KEEP:]
        _client_log_append(rec)


# The kiosk always requests /?panel=N&bezel=... . Persist only the programme,
# independently of the temporary scene/dice overrides and sequencer settings.
CONTENT_FILE = os.path.join(HERE, "content.json")
CONTENT_PAGES = {"christmas": "index.html", "aquarium": "aquarium.html",
                 "aquarium-camera": "aquarium.html"}
CONTENT = "christmas"


# First value of each tuple is the default. No camera activation via scene settings.
WATER_OPTIONS = {
    "scene": ("blue", "lagoon", "night"),
    "speed": (1, .6, 1.4),
    "glow": (1, .65, 1.4),
    "density": (23, 12, 6),
    "fish": (5, 2, 0, 10, 15, 25, 35, 50),
    "tropical": (0, 2, 5, 10, 15, 25, 35, 50),
    "lure": (1, 0),
    "surface": (175, 140, 225),
    "eyeOffset": (0,),
    "fixedView": ([0, 0, 200],),  # right, up, distance in cm
    "bottom": (135, 115, 160),
    "tank": (2800, 1800, 3800),
    "sound": ("off", "normal", "sensitive"),
    "snails": (3, 0),
    "gain": (1, .5, 1.35),
    "bezel": (-1,) + tuple(range(161)),  # -1 selects the kiosk default
    "height6": (0, 810, 540),
    "fusion": ("multi", "single", "assist"),
    "motion": ("film", "classic", "euro"),
    "depthMode": ("standard", "relative"),
    # Per axis: cutoff Hz, beta/cm, derivative cutoff Hz, dead band mm. Last: render ms.
    "euroTune": ([.8,.03,1,3, .6,.03,1,4, .4,.02,1,10, 40],),
    "spacing": (528,),
    "scan": ("fixed", "auto", "hd"),
    "detector": ("yunet", "pico"),
}


# Optical axis pitch per iMac. Positive angles point above the horizon.
PITCH_KEYS = tuple("pitch%d" % n for n in range(1, 7))
PITCH_VALUES = (0,) + tuple(range(1, 31)) + tuple(range(-30, 0))
WATER_OPTIONS.update(dict.fromkeys(PITCH_KEYS, PITCH_VALUES))


ROLL_KEYS = tuple("roll%d" % n for n in range(1, 7))
WATER_OPTIONS.update(dict.fromkeys(ROLL_KEYS, (0,)))

TILT_KEYS = tuple("tilt%d" % n for n in range(1, 7))
WATER_OPTIONS.update(dict.fromkeys(TILT_KEYS, (0,)))
LENS_KEYS = tuple("lens%d" % n for n in range(1, 7))
WATER_OPTIONS.update(dict.fromkeys(LENS_KEYS, ([60, 0, 0],)))
ROI_KEYS = tuple("roi%d" % n for n in range(1, 7))
# [top %, bottom %, processing width]. Keep full height for existing setups.
WATER_OPTIONS.update(dict.fromkeys(ROI_KEYS, ([0, 100, 384],)))
PREVIEW = {"panel": 0, "until": 0}
# Temporary projection check. Never restore a test pattern on scheduled startup.
GRID = {}


def grid_state(now):
    if not GRID or not 0 <= now-GRID["started"] < 300000:
        GRID.clear()
        return None
    return dict(GRID)


def grid_command(data, now):
    with CTL_LOCK, VIEW_LOCK:
        mode = data.get("mode")
        if mode == "off":
            GRID.clear()
            return
        if CONTENT == "christmas" or mode not in ("fixed", "current") or calibration_state(now):
            raise ValueError("grid unavailable")
        pattern = data.get("pattern", "grid")
        if pattern not in ("grid", "tank"):
            raise ValueError("invalid pattern")
        xyz = [data.get(k) for k in ("x", "height", "distance")]
        if mode == "fixed" and not _valid_option("fixedView", xyz):
            raise ValueError("invalid grid position")
        PREVIEW.update(panel=0, until=0)
        GRID.clear()
        GRID.update(started=now, mode=mode, pattern=pattern, xyz=xyz if mode == "fixed" else None)



def _water_defaults():
    return dict((k, choices[0]) for k, choices in WATER_OPTIONS.items())


CAMERA_PREF = False
WATER = _water_defaults()
WATER_OFFSET = 0
WAVE_AT = 0


# Volatile, wall-clock effects. The completed distance is retained so fish
# never jump back to their pre-burst positions when another sound arrives.
ALARM = {"alarmAt": 0, "runs": 0}
MICS = {}


def sound_event(now, delay):
    # CTL_LOCK held. Combine reports from all panels and ignore echoes.
    if ALARM["alarmAt"] and now-ALARM["alarmAt"] < 9000:
        return
    if ALARM["alarmAt"]:
        ALARM["runs"] += 1
    ALARM["alarmAt"] = now + delay


def sound_poll(data):
    if not isinstance(data, dict):
        raise ValueError()
    panel, status, hit = data.get("panel"), data.get("status"), data.get("hit")
    if (type(panel) is not int or not 1 <= panel <= 6 or type(hit) is not bool
            or status not in ("ready", "waiting", "blocked", "missing", "paused")):
        raise ValueError()
    with CTL_LOCK:
        now = int(time.time()*1000)
        active = CONTENT != "christmas" and WATER["sound"] != "off"
        if active:
            MICS[str(panel)] = (now, status)
            if hit and status == "ready":
                sound_event(now, 320)
        return dict(ALARM, active=active)


def _valid_option(key, value):
    if key == "fixedView":
        return (isinstance(value, list) and len(value) == 3 and
                all(type(v) is int and lo <= v <= hi for v, lo, hi in
                    zip(value, (-200, -100, 40), (200, 100, 800))))
    if key == "euroTune":
        return (isinstance(value, list) and len(value) == 13 and
                all(_is_number(x) and lo <= x <= hi for x, lo, hi in
                    zip(value, [.1,0,.1,0]*3+[10], [4,.5,5,50]*3+[300])))
    if key in ROLL_KEYS:
        return _is_number(value) and -10 <= value <= 10
    if key in PITCH_KEYS:
        return _is_number(value) and -30 <= value <= 30 and abs(value*10-round(value*10)) < 1e-7
    if key in TILT_KEYS:
        return _is_number(value) and -15 <= value <= 25
    if key == "eyeOffset":
        return type(value) is int and -600 <= value <= 400
    if key == "spacing":
        return type(value) is int and 450 <= value <= 800
    if key in LENS_KEYS:
        return (isinstance(value, list) and len(value) == 3 and
                all(_is_number(v) and lo <= v <= hi for v, lo, hi in
                    zip(value, (35, -25, -200), (95, 25, 200))))
    if key in ROI_KEYS:
        return (isinstance(value, list) and len(value) == 3
                and all(type(n) is int for n in value)
                and 0 <= value[0] <= value[1]-25 <= 75
                and value[2] in (384, 512, 640))
    return (isinstance(key, str_types) and key in WATER_OPTIONS
            and not isinstance(value, bool) and value in WATER_OPTIONS[key])


def _save_selection(name, settings, camera):
    tmp = CONTENT_FILE + ".tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(json.dumps({"content": name, "aquarium": settings, "camera": camera}).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.rename(tmp, CONTENT_FILE)
    except (OSError, IOError):
        raise IOError("content.json save failed")


def _water_command(cmd, data):
    global WATER, WATER_OFFSET, WAVE_AT
    with CTL_LOCK:
        if CONTENT == "christmas":
            raise ValueError("aquarium inactive")
        now = int(time.time()*1000)
        if cmd == "aquarium.alarm":
            sound_event(now, 1500 if WATER["sound"] == "off" else 320)
            return
        if cmd == "aquarium.wave":
            WAVE_AT = now + 1800
            return
        if cmd == "aquarium.reset":
            new = _water_defaults()
        else:
            key, value = data.get("key"), data.get("value")
            keys = {"tiltAll": TILT_KEYS, "pitchAll": PITCH_KEYS, "rollAll": ROLL_KEYS, "roiAll": ROI_KEYS}.get(key, (key,)) if isinstance(key, str_types) else (key,)
            if key == "fixedView" and CONTENT != "aquarium":
                raise ValueError("turn off tracking first")
            if not _valid_option(keys[0], value):
                raise ValueError("invalid aquarium option")
            new = dict(WATER)
            for setting in keys:
                new[setting] = value
        _save_selection(CONTENT, new, CAMERA_PREF)
        if cmd == "aquarium.set" and key == "fixedView":
            GRID.clear()
        # Keep simulated time continuous when changing the common playback rate.
        WATER_OFFSET += now * (WATER["speed"] - new["speed"])
        geometry = LENS_KEYS + ROLL_KEYS + PITCH_KEYS + ("spacing", "fusion", "scan")
        with VIEW_LOCK:
            changed = any(new[k] != WATER[k] for k in geometry)
            if new["sound"] == "off":
                MICS.clear()
            switch = (new["motion"] == "euro") != (WATER["motion"] == "euro")
            if switch or new["depthMode"] != WATER["depthMode"]:
                VIEW.depth = RelativeDepth()
            WATER = new
            if changed or cmd == "aquarium.reset":
                CAL.clear()
                VIEW.__init__()
            elif switch:
                # Keep the current virtual camera and fish waypoints across A/B changes.
                VIEW.multi = MultiView(new)
                VIEW.euro, VIEW.euro_at = [], None
                VIEW.source = VIEW.accepted = VIEW.jump = None
                VIEW.velocity = [0., 0., 0.]
                VIEW.walk = WalkMotion()
                VIEW.seen.clear()
                VIEW.history.clear()
                VIEW.raw = None
        if cmd == "aquarium.reset":
            WAVE_AT = 0


def _content_ready(name):
    if not isinstance(name, str_types) or name not in CONTENT_PAGES:
        return False
    files = [CONTENT_PAGES[name]]
    if name == "aquarium-camera":
        files += ["head/zoom.js", "head/view.js", "head/detect.js", "head/pico.js", "head/facefinder"]
    return all(os.path.isfile(os.path.join(HERE, f)) for f in files)


def _content_load():
    global CONTENT, WATER, WATER_OFFSET, WAVE_AT, CAMERA_PREF
    CAMERA_PREF = False
    WATER, WATER_OFFSET, WAVE_AT = _water_defaults(), 0, 0
    CONTENT = "christmas"
    if not os.path.exists(CONTENT_FILE):
        return
    try:
        with open(CONTENT_FILE, "rb") as f:
            saved = json.loads(f.read().decode("utf-8"))
        name = saved["content"]
        if isinstance(saved.get("aquarium"), dict):
            for key, value in saved["aquarium"].items():
                if key == "surface" and value == 134:  # rc.8
                    value = 140
                if _valid_option(key, value):
                    WATER[key] = value
        if not _content_ready(name):
            raise ValueError("unknown or incomplete content")
        CONTENT = name
        CAMERA_PREF = (name == "aquarium-camera" or
                       (name == "christmas" and saved.get("camera") is True))
    except (IOError, OSError, ValueError, KeyError, TypeError) as e:
        _log("content.json: using christmas (%s)" % e)


def _select_content(name, switch=False, camera_only=False):
    global CONTENT, WAVE_AT, CAMERA_PREF, WATCHDOG_EPOCH
    with CTL_LOCK:
        if camera_only and CONTENT == "christmas":
            raise ValueError("aquarium inactive")
        if switch:
            if name not in ("christmas", "aquarium"):
                raise ValueError("bad exhibition")
            if name == "aquarium" and CAMERA_PREF:
                name = "aquarium-camera"
        if not _content_ready(name):
            raise ValueError("unknown or incomplete content")
        camera = CAMERA_PREF if name == "christmas" else name == "aquarium-camera"
        _save_selection(name, WATER, camera)
        if name == "christmas":
            MICS.clear()
            ALARM.update(alarmAt=0, runs=0)
            WAVE_AT = 0
        if name != CONTENT:
            GRID.clear()
            PREVIEW.update(panel=0, until=0)
            with VIEW_LOCK:
                VIEW.__init__()
                METRICS.clear()
                JITTER.reset()
                CAL.clear()
            WATCHDOG_EPOCH = int(time.time()*1000)
        CONTENT, CAMERA_PREF = name, camera


def water_snapshot(now):
    mics = dict((k, v) for k, (at, v) in MICS.items() if now-at < 4000)
    return dict(WATER, offset=WATER_OFFSET, waveAt=WAVE_AT, mics=mics, **ALARM)


def ctl_snapshot():
    now = int(time.time() * 1000)
    with CTL_LOCK:
        content = CONTENT
        grid = grid_state(now)
        preview = PREVIEW["panel"] if now < min(PREVIEW["until"], DEBUG_UNTIL) else 0
        watchdog_epoch = WATCHDOG_EPOCH
        camera = CAMERA_PREF
        aquarium = water_snapshot(now)
        with VIEW_LOCK:
            calibration = calibration_state(now)
        exhibit = dict(CTL["exhibit"])
        inter = dict(CTL["inter"])
        dice = dict(CTL["dice"])
    with MSG_LOCK:
        msgs = [dict(m) for m in MSGS["items"]]
    with DICE_LOCK:
        dice["panels"] = dict((str(p), list(DICE["panels"][p]))
                              for p in DICE_PANELS)
        dice["history"] = [{"at": h["at"], "text": h["text"]}
                            for h in DICE["history"][:DICE_HISTORY_SEND]]
    with SEQ_LOCK:
        sequencer = {"panels": dict(
            (str(p), _seq_copy_panel(SEQ["panels"][p])) for p in SEQ_PANELS),
            "reload": SEQ["reload"]}
    with CLIENT_LOCK:
        clients = dict((str(p), dict(CLIENTS[p])) for p in CLIENTS)
        watchdogs = dict((p, dict(v)) for p, v in WATCHDOGS.items())
        client_logs = [dict(r) for r in CLIENT_LOGS[:CLIENT_LOGS_SEND]]
    return {"now": now, "grid": grid, "calibration": calibration, "previewPanel": preview, "aquariumDebug": now < DEBUG_UNTIL, "content": content, "exhibit": exhibit, "inter": inter,
            "camera": camera, "aquarium": aquarium, "messages": msgs, "dice": dice, "sequencer": sequencer,
            "watchdogEpoch": watchdog_epoch, "watchdogs": watchdogs,
            "clients": clients, "clientLogs": client_logs}


def ctl_command(data):
    """POST /control のコマンドを適用し、新しいスナップショットを返す。
    不正なコマンドは ValueError (→ 400)。"""
    cmd = data.get("cmd")
    now = int(time.time() * 1000)
    if cmd == "exhibition.select":
        _select_content(data.get("content"), switch=True)
    elif cmd == "aquarium.grid":
        grid_command(data, now)
    elif cmd == "aquarium.room":
        room_command(data, now)
    elif cmd == "aquarium.calibrate":
        calibration_command(data, now)
    elif cmd == "aquarium.preview":
        panel = data.get("panel")
        with CTL_LOCK:
            if type(panel) is not int or not 0 <= panel <= 6:
                raise ValueError("bad preview panel")
            if panel and (CONTENT != "aquarium-camera" or now >= DEBUG_UNTIL or grid_state(now)):
                raise ValueError("open camera diagnostics first")
            PREVIEW.update(panel=panel, until=now+60000 if panel else 0)
    elif cmd == "aquarium.camera":
        if not isinstance(data.get("enabled"), bool):
            raise ValueError("bad camera mode")
        _select_content("aquarium-camera" if data["enabled"] else "aquarium",
                        camera_only=True)
    elif cmd == "content.select":  # compatibility with v3.6 remote
        _select_content(data.get("content"))
    elif cmd in ("aquarium.set", "aquarium.reset", "aquarium.wave", "aquarium.alarm"):
        _water_command(cmd, data)
    elif cmd in ("exhibit.force", "exhibit.auto"):
        with CTL_LOCK:
            ex = CTL["exhibit"]
            prev = None
            if ex["mode"] == "force":
                prev = {"edition": ex["edition"], "scene": ex["scene"],
                        "anchor": ex["anchor"]}
            if cmd == "exhibit.force":
                edition = data.get("edition")
                scene = data.get("scene")
                if edition not in ("A", "B"):
                    raise ValueError("bad edition")
                if not isinstance(scene, int) or isinstance(scene, bool) \
                        or scene < 0 or scene > 2:
                    raise ValueError("bad scene")
                CTL["exhibit"] = {"mode": "force", "edition": edition,
                                  "scene": scene, "anchor": now,
                                  "prev": prev, "seq": ex["seq"] + 1}
            else:
                CTL["exhibit"] = {"mode": "auto", "edition": None,
                                  "scene": None, "anchor": now,
                                  "prev": prev, "seq": ex["seq"] + 1}
    elif cmd in ("inter.on", "inter.off", "inter.auto"):
        with CTL_LOCK:
            it = CTL["inter"]
            mode = cmd.split(".")[1]
            CTL["inter"] = {"mode": mode, "anchor": now, "seq": it["seq"] + 1}
    elif cmd == "msg.add":
        text = data.get("text")
        if not isinstance(text, str_types):
            raise ValueError("bad text")
        text = text.strip()
        if not text:
            raise ValueError("empty text")
        if len(text) > MSG_MAX_LEN:
            raise ValueError("text too long")
        with MSG_LOCK:
            if len(MSGS["items"]) >= MSG_MAX_ITEMS:
                raise ValueError("too many messages")
            MSGS["items"].append({"id": MSGS["nextId"], "text": text})
            MSGS["nextId"] += 1
            _msg_save()
    elif cmd == "msg.del":
        mid = data.get("id")
        if not isinstance(mid, int_types) or isinstance(mid, bool):
            raise ValueError("bad id")
        with MSG_LOCK:
            before = len(MSGS["items"])
            MSGS["items"] = [m for m in MSGS["items"] if m["id"] != mid]
            if len(MSGS["items"]) == before:
                raise ValueError("no such id")
            _msg_save()
    elif cmd == "msg.reset":
        # 登録を全件消去して空のまま永続化する (クライアントは登録が
        # 空なら組み込みメッセージにフォールバックする)。
        with MSG_LOCK:
            MSGS["items"] = []
            MSGS["nextId"] = 1
            _msg_save()
    elif cmd in ("dice.on", "dice.roll"):
        with CTL_LOCK:
            with DICE_LOCK:
                if cmd == "dice.roll" and CTL["dice"]["mode"] != "on":
                    raise ValueError("dice is off")
                _dice_roll(now)
    elif cmd == "dice.off":
        with CTL_LOCK:
            d = CTL["dice"]
            CTL["dice"] = {"mode": "off", "anchor": d["anchor"],
                           "result": d["result"], "seq": d["seq"] + 1}
    elif cmd in ("dice.faces", "dice.faces.all"):
        # 台別設定: panel (1〜5) と、その台の 6 面だけを更新する。
        # panel が "all" (または cmd が dice.faces.all) の場合は同じ
        # 6 面を 5 台全てにコピーする。全台ぶんを 1 回の dice.json
        # 書き込みで原子的に保存する。
        panel = data.get("panel")
        copy_all = (cmd == "dice.faces.all" or panel == "all")
        if not copy_all:
            if not isinstance(panel, int_types) or isinstance(panel, bool) \
                    or panel not in DICE_PANELS:
                raise ValueError("bad panel")
        faces = data.get("faces")
        if not isinstance(faces, list) or len(faces) != 6:
            raise ValueError("need 6 faces")
        for x in faces:
            if not _valid_face(x):
                raise ValueError("each face must be 1 character")
        with DICE_LOCK:
            if copy_all:
                for p in DICE_PANELS:
                    DICE["panels"][p] = list(faces)
            else:
                DICE["panels"][panel] = list(faces)
            _dice_save()
    elif cmd == "dice.reset":
        # 全台の文字セットを初期値 (壱・弐・参・肆・伍・陸) に戻して
        # 永続化する。履歴はそのまま (文字列は振った時点のものを保持)。
        with DICE_LOCK:
            DICE["panels"] = _default_panels()
            _dice_save()
    elif cmd == "dice.history.clear":
        # 履歴だけを消す。文字セットは変えない。
        with DICE_LOCK:
            DICE["history"] = []
            _dice_save()
    elif cmd == "seq.save":
        # 台単位のシーケンス保存。保存したら再読み込みカウンタを
        # 進めて、全クライアントに再読み込みを促す (強制配信)。
        panel = data.get("panel")
        if not isinstance(panel, int_types) or isinstance(panel, bool) \
                or panel not in SEQ_PANELS:
            raise ValueError("bad panel")
        v = _valid_seq_panel(data)
        if v is None:
            raise ValueError("bad sequence")
        with SEQ_LOCK:
            SEQ["panels"][panel] = v
            SEQ["reload"] += 1
            _seq_save()
    elif cmd == "seq.reset":
        # デフォルトに戻す。panel 指定があればその台だけ、無ければ全台。
        # こちらも再読み込みカウンタを進める。
        panel = data.get("panel")
        if panel is not None and (not isinstance(panel, int_types)
                                  or isinstance(panel, bool)
                                  or panel not in SEQ_PANELS):
            raise ValueError("bad panel")
        with SEQ_LOCK:
            if panel is None:
                SEQ["panels"] = _seq_defaults()
            else:
                SEQ["panels"][panel] = _seq_default_panel(panel)
            SEQ["reload"] += 1
            _seq_save()
    elif cmd == "seq.reload":
        # シーケンスは変えず、各クライアントに再読み込みだけを促す。
        with SEQ_LOCK:
            SEQ["reload"] += 1
            _seq_save()
    else:
        raise ValueError("unknown cmd")
    return ctl_snapshot()


def sense_store(panel, vals):
    with SENSE_LOCK:
        SENSE[panel] = (int(time.time() * 1000), vals)


def sense_snapshot():
    now = int(time.time() * 1000)
    with SENSE_LOCK:
        items = list(SENSE.items())
    out = {}
    for panel, (recv, vals) in items:
        age = now - recv
        if age > SENSE_STALE_MS:
            continue
        d = dict(vals)
        d["age"] = age
        out[str(panel)] = d
    return {"now": now, "panels": out}


def _send_json(handler, code, obj):
    body = json.dumps(obj).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


# Metres from the middle of the camera row. Positive Y is up, Z faces the audience.
class Optics(object):
    def __init__(self, settings, panel):
        fov, yaw, height = settings["lens%d" % panel]
        self.x = (panel-3.5)*settings["spacing"]*.001
        self.y = height*.001
        self.f = .5/math.tan(math.radians(fov/2.))
        a, b = math.radians(yaw), math.radians(settings["pitch%d" % panel])
        self.c, self.s = math.cos(a), math.sin(a)
        self.cp, self.sp = math.cos(b), math.sin(b)
        roll = math.radians(settings.get("roll%d" % panel, 0))
        self.cr, self.sr = math.cos(roll), math.sin(roll)

    def ray(self, box, aspect):
        u, v = (box[0]-.5)/self.f, (.5-box[1])/aspect/self.f
        u,v = u*self.cr-v*self.sr, u*self.sr+v*self.cr
        z = self.cp-v*self.sp
        depth = z*self.c-u*self.s
        if depth < .2:
            return None
        # x(z), y(z) slopes and physical face width per metre of depth.
        return ((u*self.c+z*self.s)/depth, (self.sp+v*self.cp)/depth,
                box[2]/(self.f*depth))

    def project(self, point):
        x, y, z = point[0]-self.x, point[1]-self.y, point[2]
        forward = x*self.s+z*self.c
        depth = forward*self.cp+y*self.sp
        if depth <= .15:
            return None
        k = self.f/depth
        u,v = k*(x*self.c-z*self.s), k*(forward*self.sp-y*self.cp)
        return [.5+u*self.cr-v*self.sr, u*self.sr+v*self.cr, .16*k]


# Volatile session. CTL_LOCK protects changes to the optics; lock order is
# CTL_LOCK then VIEW_LOCK. Only normalised marker geometry crosses the LAN.
CAL = {}


def marker_fit(box, distance):
    # A 180 mm square parallel to the wall, centred on its normal at lens height.
    # Coordinates and both spans use image width as unit, positive v upward.
    u, v, w, h = box
    f = w*distance/.18
    for _ in range(8):
        b = -math.atan(v/f)
        a = -math.atan(u*math.cos(b)/f)
        f = w*distance/.18*math.cos(a)**2*math.cos(b)
    fov = math.degrees(2*math.atan(.5/f))
    yaw, pitch = math.degrees(a), math.degrees(b)
    expected = .18*f/(distance*math.cos(a)*math.cos(b)**2)
    if (abs(h/expected-1) > .09 or not 35 <= fov <= 95 or
            abs(yaw)>25 or abs(pitch)>30):
        return None
    return [round(fov, 2), round(yaw, 2), round(pitch, 1)]


def marker_point(panel, box):
    cam = Optics(WATER, panel)
    u, v, w, h = box
    u, v = u/cam.f, v/cam.f
    # From the projected horizontal and vertical spans recover optical depth.
    d = .09*cam.f*((cam.c-u*cam.cp*cam.s)/w+(cam.cp-v*cam.sp)/h)
    forward = cam.cp-v*cam.sp
    return [round(k*d, 4) for k in (u*cam.c+forward*cam.s, cam.sp+v*cam.cp,
                                      forward*cam.c-u*cam.s)]


ROOM_MS = 15000


def median_room(values):
    a = sorted(values)
    return (a[len(a)//2]+a[(len(a)-1)//2])*.5


def room_state(now):
    remaining = max(0, CAL["id"] + ROOM_MS - now)
    rows = {}
    for p, samples in CAL["room"].items():
        good = [s for s in samples if s[1][0]]
        row = rows[str(p)] = dict(total=len(samples), valid=len(good), ready=False)
        if not good:
            continue
        angles = list(zip(*(s[1][1:3] for s in good)))
        pitch, roll = [median_room(a) for a in angles]
        stable = [s for s in good if abs(s[1][1]-pitch)<=.6 and abs(s[1][2]-roll)<=.4]
        row.update(pitch=round(pitch,1), roll=round(roll,1),
                   lines=int(median_room([s[1][3] for s in good])),
                   confidence=int(100.*len(stable)/len(samples)),
                   ready=not remaining and len(stable)>=12 and len(stable)>=.75*len(samples)
                   and stable[-1][0]-stable[0][0]>=9000)
    accepted = [r for r in rows.values() if r["ready"]]
    if len(accepted)>=3:
        a,b = [median_room([r[k] for r in accepted]) for k in ("pitch","roll")]
        for r in accepted:
            if abs(r["pitch"]-a)>3 or abs(r["roll"]-b)>2:
                r.update(ready=False, outlier=True)
    return dict(room=True, id=CAL["id"], panel=CAL["panel"], remaining=remaining,
                results=rows, saved=CAL["saved"])


def room_command(data, now):
    with CTL_LOCK, VIEW_LOCK:
        if CONTENT != "aquarium-camera":
            raise ValueError("enable camera first")
        action = data.get("action")
        state = calibration_state(now)
        if action == "start":
            p = data.get("panel")
            if state or type(p) is not int or not 0<=p<=6:
                raise ValueError("busy or invalid panel")
            GRID.clear()
            PREVIEW.update(panel=0,until=0)
            CAL.update(id=now,panel=p,saved=False,room={i:[] for i in ([p] if p else range(1,7))})
            return
        if not state or not state.get("room") or state["id"]!=data.get("id"):
            raise ValueError("expired room session")
        if action=="stop":
            CAL.clear()
            return
        new = dict(WATER)
        if action=="undo" and CAL["saved"]:
            new.update(CAL["before"])
            saved = False
        elif action=="apply" and not CAL["saved"]:
            changes = {}
            for p,r in state["results"].items():
                if r["ready"]:
                    changes.update({"pitch"+p:r["pitch"], "roll"+p:r["roll"]})
            if not changes:
                raise ValueError("no reliable estimates")
            CAL["before"] = {k:WATER[k] for k in changes}
            new.update(changes)
            saved = True
        else:
            raise ValueError("invalid room command")
        _save_selection(CONTENT,new,CAMERA_PREF)
        WATER.update(new)
        CAL["saved"] = saved
        VIEW.__init__()


def calibration_state(now):
    if not CAL or not 0 <= now-CAL["id"] < 300000:
        CAL.clear()
        return None
    if "room" in CAL:
        return room_state(now)
    samples = CAL["samples"]
    samples[:] = [(t,b) for t,b in samples if now-t < 1300]
    out = dict((k,CAL[k]) for k in ("id","panel","distance","saved"))
    if not samples or now-samples[-1][0] > 420:
        return out
    recent = samples[-3:]
    mean = [sum(col)/len(recent) for col in zip(*(b for _,b in recent))]
    out["point"] = marker_point(out["panel"], mean)
    if len(samples)>=8 and samples[-1][0]-samples[0][0]>=700:
        cols = list(zip(*(b for _,b in samples)))
        if all(max(c)-min(c)<.006 for c in cols):
            box = [sum(c)/len(c) for c in cols]
            out["fit"] = marker_fit(box, out["distance"]*.001)
            if out["fit"]:
                # At lens height, v = -f*tan(pitch), independent of yaw and range.
                cam = Optics(WATER, out["panel"])
                pitch = -math.degrees(math.atan(box[1]/cam.f))
                if abs(pitch) <= 30:
                    out["axisPitch"] = round(pitch, 1)
    return out


def calibration_command(data, now):
    with CTL_LOCK, VIEW_LOCK:
        if CONTENT != "aquarium-camera":
            raise ValueError("enable camera first")
        if calibration_state(now) and "room" in CAL:
            raise ValueError("room calibration active")
        if data.get("action") == "stop":
            CAL.clear()
        elif data.get("action") == "start":
            i, mm = data.get("panel"), data.get("distance")
            if type(i) is not int or not 1<=i<=6 or type(mm) is not int or not 900<=mm<=2500:
                raise ValueError("bad reference")
            GRID.clear()
            CAL.update(id=now,panel=i,distance=mm,samples=[],saved=False)
            PREVIEW.update(panel=0,until=0)
        elif data.get("action") == "apply":
            state = calibration_state(now)
            if not state or state["id"]!=data.get("id") or not state.get("fit") or state["saved"]:
                raise ValueError("unstable marker")
            fov,yaw,pitch = state["fit"]
            key = "lens%d"%state["panel"]
            new = dict(WATER)
            part = data.get("part", "all")
            if part == "axis" and "axisPitch" in state:
                pitch = state["axisPitch"]
            elif part == "all":
                new[key] = [fov,yaw,WATER[key][2]]
            else:
                raise ValueError("invalid calibration scope")
            new["pitch%d"%state["panel"]] = pitch
            _save_selection(CONTENT,new,CAMERA_PREF)
            WATER.update(new)
            CAL["saved"] = True
        else:
            raise ValueError("bad calibration")
        VIEW.__init__()


def separation(a, b):
    return math.sqrt(sum((x-y)**2 for x, y in zip(a, b)))


class AxisFilter(object):
    # Constant velocity Kalman filter with acceleration process noise.
    def __init__(self, x):
        self.x, self.v = x, 0.
        self.a, self.b, self.c = .003, 0., .8

    def correct(self, x, dt, noise):
        a = self.a+2*dt*self.b+dt*dt*self.c+4*dt**4
        b = self.b+dt*self.c+8*dt**3
        c = self.c+16*dt**2
        k, l = a/(a+noise), b/(a+noise)
        self.x += dt*self.v
        err = x-self.x
        self.x += k*err
        self.v = min(2., max(-2., self.v+l*err))
        self.a, self.b, self.c = (1-k)*a, (1-k)*b, c-l*b


class MultiView(object):
    def __init__(self, settings):
        self.measurement = None
        self.spacing = settings["spacing"]*.001
        self.cams = dict((i, Optics(settings, i)) for i in range(1, 7))
        self.rays, self.axes, self.members = {}, [], []
        self.at, self.error, self.trail = 0, 0., []
        self.pending = None

    def predict(self, now):
        dt = min(.35, max(0., (now-self.at)*.001))
        return [a.x+dt*a.v for a in self.axes]

    def fit(self, ids):
        # Least squares intersection in the XZ and YZ planes at one common Z.
        rows = [(self.cams[i].x, self.cams[i].y)+self.rays[i][1][:2] for i in ids]
        x, y, u, v = [sum(col)/float(len(rows)) for col in zip(*rows)]
        den = sum((a-u)**2+(b-v)**2 for _, _, a, b in rows)
        if den < .004:
            return None
        z = -sum((p-x)*(a-u)+(q-y)*(b-v) for p, q, a, b in rows)/den
        if .3 <= z <= 10.:
            return [x+u*z, y+v*z, z]

    def residual(self, i, pos):
        cam = self.cams[i]
        u, v, size = self.rays[i][1]
        x, y, z = pos
        if not .095 <= size*z <= .245:
            return 99.
        return math.hypot(x-cam.x-z*u, y-cam.y-z*v)

    def observe(self, now, panel, stamp, box, aspect):
        self.rays = dict((i, r) for i, r in self.rays.items() if 0 <= now-r[0] <= 300)
        if self.axes and now-self.at > 700:
            self.axes, self.members, self.trail = [], [], []
            self.pending = None
        if not box or not aspect or stamp is None or not 0 <= now-stamp <= 300:
            return
        ray = self.cams[panel].ray(box, aspect)
        if not ray or stamp <= self.rays.get(panel, (-1,))[0]:
            return
        self.rays[panel] = (stamp, ray)
        best = None
        # Seed with pairs including this new measurement. Old pairs cannot renew a track.
        for other in self.rays:
            if other == panel:
                continue
            t = self.rays[other][0]
            if abs(t-stamp) > 140:
                continue
            pos = self.fit([panel, other])
            if not pos:
                continue
            ids = [i for i, (at, r) in self.rays.items()
                   if max(t, stamp)-140 <= at <= min(t, stamp)+140
                   and self.residual(i, pos) < .045+.018*pos[2]
                   and .66 < r[2]/max(.001, ray[2]) < 1.5]
            if panel not in ids or other not in ids:
                continue
            # All contributors must fit in a single time window.
            earliest = min(self.rays[i][0] for i in ids)
            ids = [i for i in ids if self.rays[i][0]-earliest <= 140]
            pos = self.fit(ids)
            if not pos:
                continue
            err = max(self.residual(i, pos) for i in ids)
            if err > .045+.018*pos[2]:
                continue
            distance = separation(pos, self.predict(now)) if self.axes and now-self.at < 450 else 0
            rank = (len(ids), -err-.2*min(distance, 1.)-.03*pos[2])
            if best is None or rank > best[0]:
                best = rank, pos, ids, err
        if not best:
            return
        _, pos, ids, err = best
        at = int(sum(self.rays[i][0] for i in ids)/float(len(ids)))
        if at < self.at:
            return
        dt = (at-self.at)*.001
        if not self.axes or dt > .55:
            self.axes = [AxisFilter(x) for x in pos]
            self.trail = []
        elif separation(self.predict(at), pos) > .38+dt*2:
            # A different person needs repeated support before switching.
            if not self.pending or at-self.pending[0] > 350 or separation(self.pending[1], pos) > .35:
                self.pending = (at, pos)
                return
            if at-self.pending[0] < 90 or (dt < .24 and pos[2] >= self.axes[2].x*.85):
                return
            self.axes = [AxisFilter(x) for x in pos]
            self.trail = []
        elif dt >= .025:
            # Small ray errors amplify in depth as the baseline narrows.
            distance_noise = max(0., pos[2]-3.)*.012
            for axis, x in zip(self.axes, pos):
                axis.correct(x, dt, (.035+err+distance_noise)**2)
        else:
            if len(ids) > len(self.members):
                # Refine a simultaneous pair with extra rays without advancing time.
                weight = 1. if len(self.trail) == 1 else .2
                for axis, x in zip(self.axes, pos):
                    axis.x += weight*(x-axis.x)
                self.measurement = pos
                self.members, self.error = sorted(ids), err
                self.trail[-1] = [axis.x for axis in self.axes]
            return
        if self.pending and separation(pos, self.pending[1]) < .35:
            self.pending = None
        self.measurement = pos
        self.at, self.members, self.error = at, sorted(ids), err
        self.trail = (self.trail+[[a.x for a in self.axes]])[-35:]

    def target(self, now, owner, seen):
        if not self.axes or now-self.at > 300:
            return None
        # Prediction remains available for search hints and outlier gating only.
        x, y, z = self.measurement if WATER["motion"] == "euro" and self.measurement else self.predict(now)
        if z < .25:
            return None
        if owner not in self.members and owner in seen and seen[owner][1][2] > .18/z:
            return None
        height = -y/self.spacing
        height = max(-2., min(2., height))
        return [3+x/self.spacing, height, min(1., max(.01386, .138564/z))]

    def hint(self, now, panel):
        if not self.axes or now-self.at > 500:
            return None
        return self.cams[panel].project(self.predict(now+160))

    def debug(self, now):
        live = self.axes and now-self.at <= 500
        return dict(point=self.predict(now) if live else None,
                    nextPoint=self.predict(now+160) if live else None,
                    hints=dict((str(i), self.hint(now, i)) for i in self.cams) if live else {},
                    members=self.members if live and now-self.at <= 300 else [],
                    trail=list(self.trail) if live else [], error=self.error if live else None,
                    rays=dict((str(i), r[1][:2]) for i, r in self.rays.items() if now-r[0] <= 300))


# Aquarium only. Coordinates in panel pitches, relative to the glass.
# Clients submit one locally confirmed candidate. No image or persistent ID.
class EuroAxis(object):
    def __init__(self, value):
        self.x = self.out = value
        self.dx = 0.

    def step(self, value, dt, config):
        cutoff, beta, derivative, mm = config
        def alpha(hz):
            r = 2.*math.pi*hz*dt
            return r/(1.+r)
        self.dx += alpha(derivative)*((value-self.x)/dt-self.dx)
        self.x += alpha(cutoff+beta*abs(self.dx))*(value-self.x)
        delta = self.x-self.out
        if abs(delta) > mm*.1:
            self.out = self.x-math.copysign(mm*.1, delta)
        return self.out


def eye_cm(eye):
    pitch = WATER["spacing"]*.1
    return [(eye[0]-3)*pitch, eye[1]*pitch, 13.8564/eye[2]]


class WalkMotion(object):
    """Confirm motion within each camera before comparing directions."""
    def __init__(self):
        self.tracks = {}
        self.votes = {}
        self.filters = {}

    def observe(self, panel, at, point):
        track = self.tracks.get(panel, [])
        if track and at <= track[-1][0]:
            return
        if track and at-track[-1][0] > 370:
            track = []
        track = [(t, p) for t, p in track if at-t <= 520]
        # Keep each camera's distance bias out of the velocity estimate.
        # AxisFilter uses metres. Its position never replaces the Euro target.
        if not track:
            self.filters[panel] = [AxisFilter(x*.01) for x in point]
        else:
            dt = (at-track[-1][0])*.001
            for axis, x, sigma in zip(self.filters[panel], point, (.045, .04, .12)):
                axis.correct(x*.01, dt, sigma*sigma)
        track.append((at, point))
        self.tracks[panel] = track
        self.votes.pop(panel, None)
        elapsed = at-track[0][0]
        if elapsed < 200:
            return
        start = track[0][1]
        mid = min(track, key=lambda q: abs(at-q[0]-elapsed*.5))[1]
        speeds = []
        for i, threshold in enumerate((32, 18, 45)):
            a, b = mid[i]-start[i], point[i]-mid[i]
            speed = (a+b)*1000./elapsed  # cm/s
            # Sparse updates can repeat one position. Require a consistent
            # direction across cameras; depth needs a third camera.
            valid = a*b >= 0
            speeds.append(speed if valid and threshold <= abs(speed) <= 300 else 0.)
        self.votes[panel] = (at, point, speeds)

    def direction(self, now, target, lead=None):
        result = [0, 0, 0]
        if not target:
            return result
        nearby = [(panel, v) for panel, (at, p, v) in self.votes.items()
                  if 0 <= now-at <= 380 and abs(p[0]-target[0]) < 55
                  and abs(p[1]-target[1]) < 40 and abs(p[2]-target[2]) < 110]
        for i in range(3):
            required = 3 if i == 2 else 2
            votes = [v[i] for _, v in nearby if v[i]]
            if len(votes) < required or min(votes)*max(votes) <= 0:
                continue
            sign = result[i] = 1 if votes[0] > 0 else -1
            if lead is None:
                continue
            # Use the slower of recent displacement and Kalman speed. Only
            # predict when fresh velocities still agree with the walk.
            speeds = sorted(min(abs(v[i]), sign*self.filters[k][i].v*100.)
                            for k, v in nearby if v[i] and now-self.votes[k][0] <= 280)
            if len(speeds) >= required and speeds[0] > 0:
                speed = speeds[(len(speeds)-1)//2]
                lead[i] = round(sign*min((15., 6., 6.)[i], speed*.12), 2)
        return result


class RelativeDepth(object):
    """Fuse ratios to per-camera references. Input cm, filter in metres."""
    def __init__(self):
        self.axis = None
        self.refs = {}
        self.initial = {}
        self.start = self.last = self.tick = None
        self.out = None

    def update(self, now, walk, target):
        # Only use observations near the selected viewer. Camera coordinates
        # have already been rotated and translated into the common frame.
        fresh = {}
        for k, track in walk.tracks.items():
            at, p = track[-1]
            if (0 <= now-at <= 340 and abs(p[0]-target[0]) < 60
                    and abs(p[1]-target[1]) < 45 and .55 < p[2]/target[2] < 1.8):
                fresh[k] = (at, p[2]*.01)
        if not fresh:
            return self.out
        latest = max(t for t, z in fresh.values())
        if self.last is None or latest-self.last > 850:
            self.__init__()
            self.start = latest
            self.out = target[2]*.01
        if self.last is not None and latest <= self.last:
            return self.out
        self.last = latest
        if self.tick is not None and latest-self.tick < 70:
            return self.out
        if self.axis is None:
            # Count each exposure once, including cameras between detections
            # when the initial window closes.
            for k, (at, z) in fresh.items():
                self.initial.setdefault(k, {})[at] = z
            if latest-self.start < 550:
                return self.out
            base = dict((k, median_room(samples.values())) for k, samples in self.initial.items()
                        if len(samples) >= 2)
            if not base:
                base = dict((k, z) for k, (_, z) in fresh.items())
            # Prefer the nearest sustained, plausible range estimate.
            middle = median_room(base.values())
            anchor = min(z for z in base.values() if z >= .68*middle)
            self.axis = AxisFilter(anchor)
            self.refs = dict((k, (max(self.initial[k]), anchor/z)) for k, z in base.items())
            self.initial.clear()
            self.tick = latest
            return self.out

        dt = min(.25, (latest-self.tick)*.001)
        self.tick = latest
        values = []
        joining = []
        for k, (at, z) in fresh.items():
            if k in self.refs and at-self.refs[k][0] <= 850:
                scale = self.refs[k][1]
                values.append(z*scale)
                self.refs[k] = (at, scale)
            else:
                joining.append(k)
        # A joining camera inherits the distance from overlapping tracks.
        # Without overlap, retain continuity and allow later relative motion.
        centre = median_room(values) if values else self.axis.x
        for k in joining:
            at, z = fresh[k]
            self.refs[k] = (at, max(.55, min(1.8, centre/z)))
        if not values:
            self.axis.v = 0.
            return self.out

        # Reject isolated changes; let coherent approach/retreat lower the
        # observation variance. Lateral motion alone does not open this gate.
        z = self.axis.x
        delta = centre-self.out
        coherent = sum(1 for k in fresh if k in walk.votes and walk.votes[k][2][2]*delta > 0)
        band = max(.04, .015*z) if coherent >= 2 else max(.08, .035*z)
        agree = sum(1 for v in values if (v-self.out)*delta > 0 and abs(v-self.out) > band*.6)
        moving = abs(delta) > band and agree >= max(2, len(values)//2+1)
        if moving:
            sigma, speed = .045, 1.65
        else:
            sigma, speed = .24, .05
            self.axis.v *= .25
        if len(values) == 1 and abs(delta) > 2*band:
            sigma, speed = .14, .42
        innovation = max(-.32, min(.32, centre-z))
        self.axis.correct(z+innovation, dt, sigma*sigma)
        self.axis.x = max(.38, min(10., self.axis.x))
        # Never snap the displayed range when a scale is acquired.
        limit = dt*max(speed, 1. if latest-self.start < 2000 else 0.)
        error = self.axis.x-self.out
        if abs(error) > .012:
            self.out += max(-limit, min(limit, error))
        return self.out


class Viewpoint(object):
    def __init__(self):
        self.multi = MultiView(WATER)
        self.boxes = {}
        self.seen = {}
        self.owner = None
        self.last = 0
        self.since = 0
        self.challenger = None
        self.tick = 0
        self.eye = [3., 0., 0., 0.]
        self.approach = [0.]*6
        self.visits = [0.]*6

        self.walk = WalkMotion()
        self.depth = RelativeDepth()
        self.samples = {}
        self.range_scale = 1.
        self.anchor = self.anchor_at = None
        self.range_samples = []
        self.euro = []
        self.euro_at = None
        self.euro_base, self.euro_count = [], 0
        self.euro_dt, self.euro_source = 0., None
        self.raw = None
        self.history = {}
        self.source = None
        self.velocity = [0., 0., 0.]
        self.cut = -1000
        self.accepted = None
        self.jump = None

    def assisted(self, target, now):
        # Retain the owner's ray. Only independent, consistent wide-baseline
        # observations can slowly change its range scale, never its bearing.
        at = self.samples[self.owner][1]
        if self.anchor != self.owner or self.anchor_at is None or at-self.anchor_at > 550:
            self.anchor, self.anchor_at = self.owner, at
            self.range_scale, self.range_samples = 1., []
        m = self.multi
        z = .138564/target[2]
        if (self.owner in m.members and len(m.members) >= 3 and
                (max(m.members)-min(m.members))*m.spacing >= .85 and
                abs(m.at-at) <= 140 and now-m.at <= 300 and m.error < .09 and
                (not self.range_samples or m.at > self.range_samples[-1][0])):
            ratio = m.measurement[2]/z
            if .8 <= ratio <= 1.2:
                self.range_samples.append((m.at, ratio))
        if at > self.anchor_at:
            dt = min(.25, (at-self.anchor_at)*.001)
            self.anchor_at = at
            self.range_samples = [(t,r) for t,r in self.range_samples[-7:] if at-t < 1100]
            values = sorted(r for _,r in self.range_samples)
            goal = 1.
            if len(values) >= 3 and values[-1]-values[0] < .08:
                goal = values[len(values)//2]
            self.range_scale += max(-.035*dt, min(.035*dt, (goal-self.range_scale)*dt/(.85+dt)))
        k = self.range_scale
        x = self.owner-.5
        y = -WATER["lens%d"%self.owner][2]/float(WATER["spacing"])
        return [x+(target[0]-x)*k, y+(target[1]-y)*k, max(.01386,min(1.,target[2]/k))]

    def euro_step(self, at, source):
        # Additional cameras may refine one exposure. Replay that one step
        # from its starting state, never advance time twice for the same frame.
        count = len(self.multi.members) if source == "multi" else 1
        if self.euro_at is not None and at < self.euro_at:
            return
        if at == self.euro_at:
            if count <= self.euro_count:
                return
        else:
            self.euro_base = [(a.x, a.dx, a.out) for a in self.euro]
            self.euro_dt = (at-(self.euro_at or 0))*.001
            self.euro_source = self.source
            self.euro_at = at
        self.euro_count = count
        dt = self.euro_dt
        if not self.euro_base or dt > .55:
            self.euro = [EuroAxis(x) for x in self.raw]
        else:
            for axis, (x, dx, out) in zip(self.euro, self.euro_base):
                axis.x, axis.out = x, out
                axis.dx = dx if self.euro_source == source else 0.
        self.source = source
        tune = WATER["euroTune"]
        v = [axis.step(self.raw[i], dt, tune[4*i:4*i+4]) if dt > 0 else axis.out
             for i, axis in enumerate(self.euro)]
        pitch = WATER["spacing"]*.1
        self.eye[:3] = [3+v[0]/pitch, v[1]/pitch, 13.8564/v[2]]

    def record(self, now, panel, drawn):
        # Match the virtual camera origin (LCD centre), gain and eye offset.
        def virtual(v, strength):
            g = WATER["gain"]
            x, height, distance = WATER["fixedView"]
            idle = 1. - strength
            # Graph Y increases downwards, saved height increases upwards.
            return [x*idle + v[0]*g*strength,
                    -height*idle + ((v[1]-15.5)*g-WATER["eyeOffset"]*.1)*strength,
                    distance*idle + v[2]*strength]
        raw = virtual(self.raw, 1.) if self.raw and self.seen else None
        corrected = virtual(eye_cm(self.eye), self.eye[3]) if self.eye[2] else None
        seq = self.samples.get(panel, (None, None))[0]
        rows = self.history.setdefault(panel, [])
        rows.append([now, raw, corrected, drawn, seq])
        del rows[:-55]

    def film_step(self, now, dt, target, source):
        # Track the optical source, not the panel that happened to report last.
        # A change of owner within a continuous triangulation is not a cut.
        # A single bad width estimate can shift inferred depth by a metre.
        # Require sustained evidence before accepting a discontinuity.
        def distant(a, b):
            return (abs(a[0]-b[0]) > .45 or abs(a[1]-b[1]) > .32 or
                    abs(.138564/a[2]-.138564/b[2]) > max(.38, .09*.138564/b[2]))
        if self.accepted is not None and distant(target, self.accepted):
            if not self.jump or distant(target, self.jump[1]):
                self.jump = (now, target)
            # Polls from the other five panels cannot confirm a cached outlier.
            observed = self.multi.at if source == "multi" else self.seen[source][0]
            if observed-self.jump[0] < 160:
                self.velocity = [0., 0., 0.]
                return
            self.cut = now
        self.jump = None
        self.accepted = target
        if self.source is not None and source != self.source:
            self.cut = now
        self.source = source
        if source == "multi" and now-self.multi.at < 180:
            # Compensate part of the display buffer during a steady lateral walk.
            lead = self.multi.axes[0].v*.080/self.multi.spacing
            target = [target[0]+max(-.18, min(.18, lead)), target[1], target[2]]
        # Critically damped motion. Preserve velocity through a handoff, ease
        # into the new measurement, and reject vertical footsteps independently.
        ramp = min(1., max(0., (now-self.cut)/750.))
        h = dt*.001
        lateral = 11.5 if source == "multi" else 6.5
        for i, omega in enumerate((4.+(lateral-4.)*ramp, 3.8, 3.6+1.4*ramp)):
            error = self.eye[i]-target[i]
            speed = self.velocity[i]
            c = speed+omega*error
            decay = math.exp(-omega*h)
            step = (error+c*h)*decay-error
            limit = (3., 1.2, .24)[i]
            # Bound changes during reacquisition or a switch to a different person.
            self.velocity[i] = max(-limit, min(limit, (speed-omega*c*h)*decay))
            self.eye[i] += max(-limit*h, min(limit*h, step))

    def update(self, now, panel, face, box=None, stamp=None, aspect=None, seq=None):
        if now < self.tick or now - self.tick > 3000:
            self.__init__()
        dt = min(150, now - self.tick)
        self.tick = now
        euro = WATER["motion"] == "euro"
        token = seq if seq is not None else stamp
        if face and token is not None:
            old = self.samples.get(panel)
            if old and (token == old[0] or (stamp is not None and stamp <= old[1])):
                if euro:
                    face = box = None
            else:
                self.samples[panel] = (token, stamp if stamp is not None and 0 <= now-stamp <= 500 else now)
        elif face:
            self.samples[panel] = (now, now)
        if WATER["fusion"] in ("multi", "assist"):
            self.multi.observe(now, panel, stamp, box, aspect)
        if face:
            if euro:
                self.walk.observe(panel, self.samples[panel][1], eye_cm(face))
            self.seen[panel] = (now, face)
            self.boxes[panel] = box
        self.seen = dict((k, v) for k, v in self.seen.items() if now-v[0] < 380)
        self.boxes = dict((k, self.boxes[k]) for k in self.seen if self.boxes.get(k))
        if self.seen:
            best = max(self.seen, key=lambda k: self.seen[k][1][2])
            active = self.seen.get(self.owner)
            # Preserve the current camera during ties or a momentary occlusion.
            if self.owner is None:
                self.owner = best
            elif best != self.owner and (not active or self.seen[best][1][2] > active[1][2]*1.15):
                if best != self.challenger:
                    self.since, self.challenger = now, best
                elif (now-self.since >= (180 if active else 100)
                      and self.seen[best][0] > self.since):
                    self.owner, self.challenger = best, None
            else:
                self.challenger = None
        else:
            self.challenger = None
        film = WATER["motion"] in ("film", "euro")
        assist = WATER["fusion"] == "assist"
        multi = None if assist else self.multi.target(now, self.owner, self.seen)
        self.input_source = None
        if self.owner in self.seen or (film and multi and self.seen):
            if self.owner in self.seen:
                self.last, target = self.seen[self.owner]
                if assist:
                    target = self.assisted(target, now)
            if multi:
                target = multi
                if film:
                    self.last = max(self.last, self.multi.at)
            if self.eye[3] < .01:
                self.accepted = self.jump = None
                self.eye[:3] = target
                self.velocity = [0., 0., 0.]
                self.source = None
            self.input_source = "multi" if multi else self.owner
            self.raw = eye_cm(target)
            if euro:
                at = self.multi.at if multi else self.samples[self.owner][1]
                self.euro_step(at, "multi" if multi else self.owner)
                if WATER["depthMode"] == "relative" and WATER["fusion"] != "single":
                    depth = self.depth.update(now, self.walk, self.raw)
                    if depth is not None:
                        self.eye[2] = .138564/depth
            elif film:
                self.film_step(now, dt, target, "multi" if multi else self.owner)
            else:
                self.source = self.accepted = self.jump = None
                self.velocity = [0., 0., 0.]
                for i, dead in enumerate((.022, .018, .008)):
                    diff = target[i] - self.eye[i]
                    if abs(diff) > (min(dead, self.eye[2]*.05) if i == 2 else dead):
                        limit = dt * (.003 if i != 2 else .00045)
                        self.eye[i] += max(-limit, min(limit, diff*dt/(118.+dt)))
        else:
            self.velocity = [0., 0., 0.]
            self.jump = None
            self.cut = now
            if now-self.last > (1000 if film else 700):
                self.owner = None
        strength = float(self.owner is not None)
        self.eye[3] += (strength-self.eye[3])*dt/((225. if strength else 530.)+dt)
        if not strength and self.eye[3] < .005:
            self.eye = [3., 0., 0., 0.]
        # Each confirmed camera moves its own waypoint. Two low-pass stages
        # give a continuous approach and departure even across owner changes.
        enabled = WATER["lure"] and CONTENT=="aquarium-camera" and not CAL
        rates = []
        for i in range(6):
            detected = bool(enabled and i+1 in self.seen)
            self.approach[i] += (float(detected)-self.approach[i])*dt/(1150.+dt)
            old = self.visits[i]
            self.visits[i] += (self.approach[i]-old)*dt/(1650.+dt)
            rates.append((self.approach[i]-self.visits[i])/1.65)
        lead = [0., 0., 0.]
        walk = self.walk.direction(now, self.raw if euro and self.input_source else None, lead)
        return {"now": now, "eye": list(self.eye),
                "walk": walk, "leadCm": lead,
                "waypoints": [round(x,5) for x in self.visits+rates],
                "hint": self.multi.hint(now, panel) if self.owner is not None else None}


VIEW = Viewpoint()
VIEW_LOCK = threading.Lock()


# Diagnostics are live only. No snapshots or positions are written to disk.
DEBUG_UNTIL = 0
METRICS = {}
CAMERA_STATES = ("off", "starting", "ready", "yunet", "pico", "insecure", "unavailable",
                 "denied", "busy", "disconnected", "detector", "error", "missing")


class JitterRelay(object):
    # VIEW_LOCK protects this short retransmission queue. The remote owns the log.
    def __init__(self):
        self.serial = 0
        self.rows = deque(maxlen=180)
        self.reset()

    def reset(self):
        self.until = 0
        self.rows.clear()

    def pull(self, now, after):
        if now >= self.until:
            self.reset()
        self.until = now+2000
        if after is None:
            after = self.serial
        rows = [row for row in self.rows if row["id"] > after]
        return dict(cursor=self.serial, rows=rows, gap=self.serial-after != len(rows),
                    at=now, settings=dict(WATER))

    def observe(self, now, panel, seq, stamp, face, box, payload):
        if now >= self.until or CONTENT != "aquarium-camera":
            if self.until:
                self.reset()
            return False
        self.serial += 1
        multi = VIEW.multi
        source = VIEW.input_source
        self.rows.append(dict(id=self.serial, at=now, panel=panel, seq=seq, capture=stamp,
                              faceCm=eye_cm(face) if face else None, box=box,
                              owner=VIEW.owner, source=source, rangeScale=VIEW.range_scale,
                              assistMembers=multi.members if WATER["fusion"]=="assist" and now-multi.at<=300 else [],
                              members=multi.members if source == "multi" else [],
                              fusionAt=multi.at if source == "multi" else None,
                              errorM=multi.error if source == "multi" else None,
                              triangulatedCm=([100*multi.measurement[0], -100*multi.measurement[1],
                                               100*multi.measurement[2]] if source == "multi" else None),
                              inputCm=VIEW.raw if source else None,
                              filteredCm=eye_cm(VIEW.eye) if VIEW.eye[2] else None,
                              strength=VIEW.eye[3], pendingJump=bool(VIEW.jump),
                              mode=WATER["motion"], calibration=bool(CAL), detail=payload))
        return True


JITTER = JitterRelay()


def handle_jitter(handler):
    try:
        size = int(handler.headers.get("Content-Length") or 0)
        if not 0 < size <= 128:
            raise ValueError()
        data = json.loads(handler.rfile.read(size).decode("utf-8"))
        after, trace = data["after"], data["trace"]
        if (type(trace) is not int or not 0 <= trace <= 6 or
                (after is not None and (type(after) not in int_types or not 0 <= after <= 2**53))):
            raise ValueError()
    except (TypeError, ValueError, KeyError):
        return _send_json(handler, 400, {"error": "bad log request"})
    snap = aquarium_debug(trace)
    with VIEW_LOCK:
        if snap["camera"] and CONTENT == "aquarium-camera":
            snap["jitter"] = JITTER.pull(int(time.time()*1000), after)
    _send_json(handler, 200, snap)


def valid_jitter_detail(data):
    # Only fixed-size numeric tuples. No pixels, landmarks, text or arbitrary fields.
    if not isinstance(data, dict) or set(data) != {"frames", "checks", "clock"}:
        return False
    for key, width, limit in (("frames", 7, 12), ("checks", 16, 4), ("clock", 4, 1)):
        rows = data[key]
        if not isinstance(rows, list) or len(rows) > limit:
            return False
        for row in rows:
            if (not isinstance(row, list) or len(row) != width or
                    not all(v is None or (_is_number(v) and -2**53 <= v <= 2**53) for v in row)):
                return False
    return True


def aquarium_debug(trace=None):
    global DEBUG_UNTIL
    now = int(time.time()*1000)
    with CTL_LOCK:
        expired = now >= DEBUG_UNTIL
        if expired:
            PREVIEW.update(panel=0, until=0)
        DEBUG_UNTIL = now + 3000
    with VIEW_LOCK:
        if expired:
            VIEW.history.clear()
        camera = CONTENT == "aquarium-camera"
        tracking = camera and 0 <= now-VIEW.tick < 700
        faces = {}
        if tracking:
            faces = dict((str(p), f) for p, (at, f) in VIEW.seen.items()
                         if 0 <= now-at < 380)
        stats = dict((str(p), m) for p, (at, m) in METRICS.items()
                     if 0 <= now-at < 4000)
        boxes = dict((str(p), box) for p, box in VIEW.boxes.items() if str(p) in faces)
        multi = VIEW.multi.debug(now) if tracking else None
        if multi:
            if WATER["fusion"] == "assist":
                multi["scale"] = VIEW.range_scale
            multi["used"] = (WATER["fusion"] == "multi" and bool(faces) and (WATER["motion"] in ("film", "euro") or VIEW.owner in VIEW.seen)
                             and VIEW.multi.target(now, VIEW.owner, VIEW.seen) is not None)
        return dict(camera=camera, faces=faces, boxes=boxes, stats=stats,
                    traces={str(i): [r for r in rows if 0 <= now-r[0] < 5000]
                            for i, rows in VIEW.history.items() if i == (trace or VIEW.owner or 1)}
                           if tracking and trace is not None else {},
                    multi=multi,
                    owner=VIEW.owner if tracking and now-VIEW.last < 700 else None,
                    eye=list(VIEW.eye) if tracking else [3., 0., 0., 0.])


def handle_metrics(handler):
    try:
        length = int(handler.headers.get("Content-Length") or 0)
        if not 0 < length <= 512:
            raise ValueError()
        data = json.loads(handler.rfile.read(length).decode("utf-8"))
        limits = {"panel": (1, 6), "fps": (0, 120), "worst": (0, 60000),
                  "rtt": (-1, 60000), "width": (1, 4096), "height": (1, 2160),
                  "bezel": (0, 160), "renderer": (-1, 650), "link": (0, 1),
                  "detect": (0, 60000)}
        # Older diagnostics clients omit the rolling detector counts.
        if isinstance(data, dict) and "inputW" in data:
            limits.update(inputW=(1, 640), inputH=(1, 2560), sourceW=(1, 16384), sourceH=(1, 16384))
        if isinstance(data, dict) and "cropW" in data:
            limits.update(cropW=(.01, 1), phase=(0, 5))
        if isinstance(data, dict) and "aspect" in data:
            limits["aspect"] = (.25, 4)
        if isinstance(data, dict) and ("hits" in data or "checks" in data):
            limits.update(hits=(0, 60), checks=(0, 60))
        if not isinstance(data, dict) or set(data) != set(limits) | {"camera"}:
            raise ValueError()
        if data["camera"] not in CAMERA_STATES or data["renderer"] not in (-1, 0, 1, 640, 650):
            raise ValueError()
        for k, (lo, hi) in limits.items():
            v = data[k]
            if not _is_number(v) or not lo <= v <= hi:
                raise ValueError()
        if "hits" in data and (type(data["hits"]) is not int or
                               type(data["checks"]) is not int or data["hits"] > data["checks"]):
            raise ValueError()
        panel = data["panel"]
        if type(panel) is not int:
            raise ValueError()
    except (TypeError, ValueError, OverflowError):
        _send_json(handler, 400, {"error": "bad metrics"})
        return
    now = int(time.time()*1000)
    with VIEW_LOCK:
        if now < DEBUG_UNTIL and CONTENT != "christmas":
            METRICS[panel] = (now, data)
    _send_json(handler, 200, {"ok": True})


def handle_view(handler):
    try:
        length = int(handler.headers.get("Content-Length") or 0)
        if not 0 < length <= 6144:
            raise ValueError()
        data = json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict) or set(data) - {"panel", "face", "box", "stamp", "aspect", "marker", "room", "session", "seq", "drawn", "detail"}:
            raise ValueError()
        detail = data.get("detail")
        if detail is not None and not valid_jitter_detail(detail):
            raise ValueError()
        panel, face = data["panel"], data["face"]
        seq, drawn = data.get("seq"), data.get("drawn")
        if seq is not None and (type(seq) not in int_types or not 0 <= seq <= 2**53):
            raise ValueError()
        if drawn is not None and (not isinstance(drawn, list) or len(drawn) != 3 or
                                  not all(_is_number(x) and -2000 <= x <= 2000 for x in drawn)):
            raise ValueError()
        room = data.get("room")
        if room is not None and (not isinstance(room,list) or len(room)!=4 or
                type(room[0]) is not bool or type(room[3]) is not int or
                not all(_is_number(x) and abs(x)<=limit for x,limit in zip(room[1:],[30,10,48])) or
                room[3]<0 or (room[0] and room[3]<5)):
            raise ValueError()
        marker = data.get("marker")
        if marker is not None and (not isinstance(marker,list) or len(marker)!=4 or
                not all(_is_number(x) and lo<=x<=hi for x,lo,hi in
                        zip(marker,(-.5,-.6,.025,.025),(.5,.6,.45,.45))) or
                not .8<=marker[2]/marker[3]<=1.25):
            raise ValueError()
        box = data.get("box")
        stamp, aspect = data.get("stamp"), data.get("aspect")
        if stamp is not None or aspect is not None:
            if (not box or type(stamp) not in int_types or not _is_number(aspect)
                    or not .25 <= aspect <= 4):
                raise ValueError()
        if box is not None and (face is None or not isinstance(box, list) or len(box) != 4
                                or not all(_is_number(v) and 0 <= v <= hi for v, hi in
                                           zip(box, (1, 1, 1, 1.2)))):
            raise ValueError()
        if type(panel) is not int or panel not in range(1, 7):
            raise ValueError()
        if face is not None:
            if not isinstance(face, list) or len(face) != 3 or not all(
                    _is_number(x) and lo <= x <= hi for x, lo, hi in
                    zip(face, (-6, -2, .0138), (6, 2, 1))):
                raise ValueError()
            face[0] += panel - .5
    except (TypeError, ValueError, OverflowError):
        _send_json(handler, 400, {"error": "bad observation"})
        return
    with VIEW_LOCK:
        now = int(time.time()*1000)
        if "room" in CAL:
            if (room and data.get("session")==CAL["id"] and panel in CAL["room"]
                    and 0<=now-CAL["id"]<ROOM_MS):
                rows = CAL["room"][panel]
                if not rows or now-rows[-1][0]>=300:
                    rows.append((now,room))
        elif CAL and data.get("session")==CAL["id"] and panel==CAL["panel"]:
            if marker is not None:
                if CAL["samples"] and now-CAL["samples"][-1][0] > 420:
                    CAL["samples"] = []
                cam = Optics(WATER, panel)
                u,v,w,h = marker
                marker = [u*cam.cr-v*cam.sr,u*cam.sr+v*cam.cr,w,h]
                CAL["samples"].append((now,marker))
                CAL["samples"] = CAL["samples"][-12:]
        snap = VIEW.update(now, panel, face, box, stamp, aspect, seq)
        if JITTER.observe(now, panel, seq, stamp, face, box, detail):
            snap["jitter"] = True
        if now < DEBUG_UNTIL and drawn is not None:
            VIEW.record(now, panel, drawn)
        elif now >= DEBUG_UNTIL:
            VIEW.history.clear()
        if CAL:
            if "room" in CAL and 0<=now-CAL["id"]<ROOM_MS:
                if panel in CAL["room"]:
                    snap["room"] = [CAL["id"], WATER["lens%d"%panel][0]]
            elif "room" not in CAL:
                snap["calibration"] = calibration_state(now)
    _send_json(handler, 200, snap)


def handle_post(handler):
    if handler.path == "/aquarium-jitter":
        return handle_jitter(handler)
    if handler.path == "/aquarium-sound":
        try:
            size = int(handler.headers.get("Content-Length") or 0)
            if not 0 < size <= 256:
                raise ValueError()
            reply = sound_poll(json.loads(handler.rfile.read(size).decode("utf8")))
        except ValueError:
            return _send_json(handler, 400, {"error": "bad sound event"})
        return _send_json(handler, 200, reply)
    if handler.path == "/aquarium-debug":
        return handle_metrics(handler)
    if handler.path == "/aquarium-view":
        return handle_view(handler)
    if handler.path.startswith("/clientlog"):
        try:
            length = int(handler.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length > CLIENT_BODY_MAX:
            _send_json(handler, 413, {"error": "too large"})
            return
        raw = handler.rfile.read(length) if length > 0 else b""
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            _send_json(handler, 400, {"error": "bad json"})
            return
        if not isinstance(data, dict):
            _send_json(handler, 400, {"error": "bad body"})
            return
        try:
            client_log_store(data)
        except ValueError as e:
            _send_json(handler, 400, {"error": str(e)})
            return
        _send_json(handler, 200, {"ok": True})
        return
    if handler.path.startswith("/control"):
        try:
            length = int(handler.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        raw = handler.rfile.read(length) if length > 0 else b""
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            _send_json(handler, 400, {"error": "bad json"})
            return
        if not isinstance(data, dict):
            _send_json(handler, 400, {"error": "bad body"})
            return
        try:
            snap = ctl_command(data)
        except (IOError, OSError):
            _send_json(handler, 500, {"error": "save failed"})
            return
        except ValueError as e:
            _send_json(handler, 400, {"error": str(e)})
            return
        _send_json(handler, 200, snap)
        return
    if not handler.path.startswith("/sense"):
        _send_json(handler, 404, {"error": "not found"})
        return
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except Exception:
        length = 0
    raw = handler.rfile.read(length) if length > 0 else b""
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        _send_json(handler, 400, {"error": "bad json"})
        return
    if not isinstance(data, dict):
        _send_json(handler, 400, {"error": "bad body"})
        return
    panel = data.get("panel")
    if not isinstance(panel, int) or isinstance(panel, bool) or panel < 1 or panel > 6:
        _send_json(handler, 400, {"error": "bad panel"})
        return
    vals = {}
    for key in ("motion", "cx", "level"):
        v = data.get(key)
        vals[key] = _clamp01(v) if _is_number(v) else 0.0
    seq = data.get("clapSeq")
    vals["clapSeq"] = int(seq) if _is_number(seq) and int(seq) >= 0 else 0
    cat = data.get("clapAt")
    vals["clapAt"] = int(cat) if _is_number(cat) and cat > 0 else 0
    sense_store(panel, vals)
    _send_json(handler, 200, {"ok": True})


if PY3:
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super(Handler, self).__init__(*args, directory=HERE, **kwargs)

        def do_GET(self):
            return handle_get(self)

        def do_POST(self):
            return handle_post(self)

        def log_message(self, fmt, *args):
            log_filtered(self, fmt, args)
else:
    class Handler(SimpleHTTPRequestHandler):
        # Python 2.7 の SimpleHTTPRequestHandler はカレントディレクトリを
        # 配信するので、起動時に HERE へ移動して対応する (下の main 参照)
        def do_GET(self):
            return handle_get(self)

        def do_POST(self):
            return handle_post(self)

        def log_message(self, fmt, *args):
            log_filtered(self, fmt, args)


REMOTE_PAGES = {
    "/control": "selector.html",
    "/control/christmas": "control.html",
    "/control/aquarium": "aquarium-control.html",
}


def handle_get(handler):
    if handler.path in ("/aquarium-debug?trace="+i for i in "0123456"):
        _send_json(handler, 200, aquarium_debug(int(handler.path[-1])))
        return
    if handler.path == "/aquarium-debug":
        _send_json(handler, 200, aquarium_debug())
        return
    if handler.path.startswith("/sense"):
        _send_json(handler, 200, sense_snapshot())
        return
    if handler.path.startswith("/state"):
        _send_json(handler, 200, ctl_snapshot())
        return
    remote = REMOTE_PAGES.get(handler.path.split("?", 1)[0].rstrip("/"))
    if remote:
        try:
            with open(os.path.join(HERE, remote), "rb") as f:
                data = f.read()
        except Exception:
            _send_json(handler, 404, {"error": remote + " not found"})
            return
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(data)
        return
    if handler.path.startswith("/time"):
        body = json.dumps({"now": int(time.time() * 1000)}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)
        return
    if handler.path.split("?", 1)[0] in ("/", "/index.html"):
        with CTL_LOCK:
            content = CONTENT
            water = water_snapshot(int(time.time()*1000))
        with open(os.path.join(HERE, CONTENT_PAGES[content]), "rb") as f:
            data = f.read()
        # The standalone aquarium.html preview never follows remote commands.
        if content != "christmas":
            data = data.replace(b'<html lang="ja">',
                                b'<html lang="ja" data-content="' +
                                content.encode("ascii") + b'" data-water="' +
                                json.dumps(water).encode("ascii").replace(b'"', b'&quot;') +
                                b'">', 1)
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(data)
        return
    # それ以外は通常の静的ファイル配信
    return SimpleHTTPRequestHandler.do_GET(handler)


def log_filtered(handler, fmt, args):
    # ログは最小限 (LaunchAgent のログファイルが育ちすぎないように)
    try:
        msg = fmt % args
    except Exception:
        msg = str(fmt)
    if "/time" not in msg and "/sense" not in msg and "/state" not in msg \
            and "/clientlog" not in msg and "/aquarium-" not in msg:
        _log("%s %s" % (handler.client_address[0], msg))


if __name__ == "__main__":
    if not PY3:
        os.chdir(HERE)
    _content_load()
    _msg_load()
    _dice_load()
    _seq_load()
    _log("Serving %s on port %d (python %s)" % (HERE, PORT, sys.version.split()[0]))
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
