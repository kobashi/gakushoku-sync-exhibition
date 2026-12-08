#!/bin/zsh

# 開きたいURL（台ごとに変更）
URL="https://example.com"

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

# サーバの応答を待つ（最大60秒）
# ログイン直後は LaunchAgent のサーバより Automator が先に動くことがあるため、
# URL が応答してから Chrome を開く。60秒待っても応答が無ければそのまま開く
# （サーバ機自身を含む全台共通。サーバが応答済みの台では即通過する）
for i in {1..30}; do
    if /usr/bin/curl -s -o /dev/null --max-time 2 "$URL"; then
        break
    fi
    sleep 2
done

# 初回起動として1回だけ、全部のフラグ付きで開く
# URLは --app= ではなく位置引数で渡す（--kiosk と --app の併用を避ける）
open -a "Google Chrome" --args \
    --kiosk \
    --no-first-run \
    --no-default-browser-check \
    --profile-directory="Default" \
    --autoplay-policy=no-user-gesture-required \
    --use-fake-ui-for-media-stream \
    --unsafely-treat-insecure-origin-as-secure="http://192.168.211.4:8000" \
    --disable-features=PreloadMediaEngagementData,MediaEngagementBypassAutoplayPolicies \
    "$URL"
