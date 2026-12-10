#!/bin/zsh

# サーバ機（台1）専用版。
# サーバ機では LaunchAgent の同期サーバと Automator の Chrome 起動が
# ログイン直後に競合し、サーバの応答を待ってから開く v3 の方式でも
# 立ち上がりが遅いと Chrome のエラー画面が出てしまうことがあった。
# この版ではサーバ URL を直接開かず、まずローカルの起動ページ
# （boot.html）を開く。boot.html がサーバの /time を2秒ごとに確認し、
# 応答が来た時点で展示ページへ移動するので、待ち時間に上限がなく
# エラー画面は出ない。他の5台は従来どおり chrome-kiosk-v3.zsh を使う。

# 起動ページの場所（キットを置いた ~/sync-exhibition の中）
BOOT_PAGE="$HOME/sync-exhibition/boot.html"

# 起動中のChromeは --args を受け取らないので、一度終了させてから起動しなおす
if pgrep -x "Google Chrome" > /dev/null; then
    pkill -x "Google Chrome"
    for i in {1..30}; do
        if ! pgrep -x "Google Chrome" > /dev/null; then
            break
        fi
        sleep 0.3
    done
fi

# 初回起動として1回だけ、全部のフラグ付きで起動ページを開く
# URLは --app= ではなく位置引数で渡す（--kiosk と --app の併用を避ける）
# 展示ページ自体は http のままなので、安全なオリジン扱いのフラグは
# v3 と同じく付けておく（boot.html から移動した後も有効）
open -a "Google Chrome" --args \
    --kiosk \
    --no-first-run \
    --no-default-browser-check \
    --profile-directory="Default" \
    --autoplay-policy=no-user-gesture-required \
    --use-fake-ui-for-media-stream \
    --unsafely-treat-insecure-origin-as-secure="http://192.168.211.4:8000" \
    --disable-features=PreloadMediaEngagementData,MediaEngagementBypassAutoplayPolicies \
    "file://$BOOT_PAGE"
