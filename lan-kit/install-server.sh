#!/bin/bash
# 学食飾り棚・同期展示 — サーバ用 iMac (左端) へのインストールスクリプト
#
# やること:
#   1. 使える python があるか確認する (3 優先、無ければ標準の 2.7)
#   2. LaunchAgent (com.kobashi.syncexhibition) を生成する
#      → ログイン時に sync-server.py を自動起動し、落ちたら自動で再起動する
#   3. launchctl で読み込む
#   4. 確認用 URL を表示する
#
# 前提: このキットが ~/sync-exhibition/ に置かれていること。
# 使い方: ターミナルで  bash ~/sync-exhibition/install-server.sh

set -u

KIT_DIR="$HOME/sync-exhibition"
LABEL="com.kobashi.syncexhibition"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_OUT="$HOME/Library/Logs/syncexhibition.log"
LOG_ERR="$HOME/Library/Logs/syncexhibition.err.log"

echo "== 同期展示サーバのインストール =="
echo "キット置き場: $KIT_DIR"

# --- 0. キットの場所を確認 ---
if [ ! -f "$KIT_DIR/sync-server.py" ] || [ ! -f "$KIT_DIR/index.html" ]; then
  echo "エラー: $KIT_DIR に sync-server.py / index.html が見つかりません。"
  echo "キット一式をホームフォルダ直下の sync-exhibition フォルダに置いてから実行してください。"
  exit 1
fi

# --- 1. python の確認 (3 が実体として動けば 3、無ければ標準の 2.7 で動かす) ---
# sync-server.py は 2.7 / 3.x 両対応。
# 注意 (2026-12-11 の実例): Catalina の /usr/bin/python3 はコマンドライン
# ツール未導入だと実体が無い xcrun スタブで、起動のたびに
# 「unable to find utility "python3"」で終了コード 72 になる。LaunchAgent が
# これを指すと KeepAlive の再試行で err.log に繰り返し記録される。
# 対策として、候補は実際に起動してメジャーバージョンまで確認できたものだけ
# 採用し、/usr/bin/python3 は最後の 3 系候補に回す。また、ターミナルの
# PATH に /usr/local/bin が通っていないと python.org 版 python3 を検出
# できないため、検出前に PATH へ前置する。
PATH="/usr/local/bin:$PATH"
export PATH

# 候補が「実行できて、メジャーバージョンが期待どおり」か確認する
py_ok() {
  # $1 = 候補パス, $2 = 期待するメジャーバージョン
  [ -n "$1" ] && [ -x "$1" ] || return 1
  "$1" -c "import sys; sys.exit(0 if sys.version_info[0] == $2 else 1)" >/dev/null 2>&1
}

PYBIN=""
for cand in /usr/local/bin/python3 "$(command -v python3 2>/dev/null || true)" /usr/bin/python3; do
  if py_ok "$cand" 3; then
    PYBIN="$cand"
    break
  fi
done
if [ -z "$PYBIN" ] && py_ok /usr/bin/python 2; then
  PYBIN="/usr/bin/python"
fi
if [ -z "$PYBIN" ]; then
  echo "エラー: 使える python が見つかりません。"
  echo "このあと表示されるダイアログで「インストール」を押して"
  echo "コマンドライン・デベロッパ・ツールを入れてから、もう一度このスクリプトを実行してください。"
  xcode-select --install 2>/dev/null || true
  exit 1
fi
echo "python: $PYBIN ($($PYBIN --version 2>&1))"

# --- 2. LaunchAgent plist を生成 ---
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PYBIN</string>
    <string>$KIT_DIR/sync-server.py</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$KIT_DIR</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>$LOG_OUT</string>
  <key>StandardErrorPath</key>
  <string>$LOG_ERR</string>
</dict>
</plist>
EOF
echo "LaunchAgent を書きました: $PLIST"

# --- 3. 読み込み (入れ直しの場合は先に外す) ---
launchctl unload "$PLIST" 2>/dev/null || true
if launchctl load -w "$PLIST"; then
  echo "launchctl で読み込みました。"
else
  echo "警告: launchctl load に失敗しました。次回ログイン時に自動起動します。"
fi

# 少し待ってから生存確認
sleep 2
if curl -s -m 3 http://localhost:8000/time >/dev/null 2>&1; then
  echo "サーバ応答 OK: http://localhost:8000/time"
else
  echo "注意: まだ http://localhost:8000/time に応答がありません。"
  echo "ファイアウォールの許可ダイアログが出ていたら「許可」を押してください。"
  echo "ログ: $LOG_ERR"
fi

# --- 4. 確認用 URL ---
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || true)"
if [ -z "${LAN_IP:-}" ]; then
  LAN_IP="$(ipconfig getifaddr en1 2>/dev/null || true)"
fi

echo ""
echo "== 確認用 URL =="
echo "この Mac で:        http://localhost:8000/time"
if [ -n "${LAN_IP:-}" ]; then
  echo "他の iMac から:     http://$LAN_IP:8000/time"
  echo "展示ページ (左端):  http://$LAN_IP:8000/?panel=1&bezel=80"
else
  echo "他の iMac から:     http://192.168.211.4:8000/time  (この Mac の Ethernet IP)"
  echo "展示ページ (左端):  http://192.168.211.4:8000/?panel=1&bezel=80"
fi
echo ""
echo "止めるとき:  launchctl unload $PLIST"
echo "ログ:        $LOG_OUT / $LOG_ERR"
