#!/bin/bash
# Read-only check for the two supported deployment ZIPs.
set -eu
cd "$(dirname "$0")"
target="$HOME/sync-exhibition/sync-server.py"
hash_file() { shasum -a 256 "$1" | cut -d ' ' -f 1; }
[ -f "$target" ] || { echo "見つかりません $target" >&2; exit 1; }
case "$(hash_file "$target")" in
  68119666ba63a8d9ace986738c4aea05d62d06882efded59e5bcbe124beecec8) echo 'server-v3.8.0' ;;
  93882e8288cccd412a2846e81dffb616f0cd59a00231b5d3b2f83bcd33e2d96f) echo 'server-triangulation' ;;
  *)
    for folder in server-v3.8.0 server-triangulation; do
      if [ -f "../$folder/sync-server.py" ] && cmp -s "../$folder/sync-server.py" "$target"; then
        echo "$folder のサーバは更新済みです。control.html も確認してください。"
        exit 0
      fi
    done
    echo "対象版を判定できません。既存サーバを上書きせず、バージョンと差分を確認してください。" >&2
    exit 1 ;;
esac
