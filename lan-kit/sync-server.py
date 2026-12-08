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
import os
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


def _log(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


# ---------- /sense の共有ストア (メモリ上のみ、記録しない) ----------
SENSE = {}            # panel (int) -> (受信時刻 ms, 値 dict)
SENSE_LOCK = threading.Lock()
SENSE_STALE_MS = 10000  # これより古い値は GET で返さない


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _clamp01(v):
    v = float(v)
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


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


def handle_post(handler):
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


def handle_get(handler):
    if handler.path.startswith("/sense"):
        _send_json(handler, 200, sense_snapshot())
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
    if handler.path == "/" or handler.path.startswith("/?"):
        # トップは index.html をキャッシュなしで返す
        with open(os.path.join(HERE, "index.html"), "rb") as f:
            data = f.read()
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
    if "/time" not in msg and "/sense" not in msg:
        _log("%s %s" % (handler.client_address[0], msg))


if __name__ == "__main__":
    if not PY3:
        os.chdir(HERE)
    _log("Serving %s on port %d (python %s)" % (HERE, PORT, sys.version.split()[0]))
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
