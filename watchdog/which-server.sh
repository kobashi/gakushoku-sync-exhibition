#!/bin/bash
# Read-only. Never infer compatibility from a version label or partial match.
set -euo pipefail
cd "$(dirname "$0")"
target="$HOME/sync-exhibition/sync-server.py"
[ -r "$target" ] && [ -f "$target" ] || { echo "台1でファイルを確認してください $target" >&2; exit 1; }
[ -s versions.txt ] || { echo "判定表がありません。新版ZIPを別フォルダへ一式展開してください。" >&2; exit 1; }

digest() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | awk '{print $1}'
  else
    openssl dgst -sha256 | awk '{print $NF}'
  fi
}

raw=$(digest < "$target")
# Accept CRLF and UTF-8 BOM only when all other bytes match the published server.
normalized=$(LC_ALL=C perl -pe 's/^\xEF\xBB\xBF// if $. == 1; s/\r\n$/\n/' "$target" | digest)
while read -r before after folder; do
  if [ "$normalized" = "$after" ]; then
    echo "$folder のサーバは更新済みです。control.html も確認してください。"
    exit 0
  fi
  if [ "$normalized" = "$before" ]; then
    if [ ! -f "../$folder/control.html" ] || [ ! -f "../$folder/sync-server.py" ] ||
       [ "$(digest < "../$folder/sync-server.py")" != "$after" ]; then
      echo "$folder の更新ファイルが見つからないか内容が異なります。新版ZIPを別フォルダへ一式展開してください。" >&2
      exit 1
    fi
    echo "$folder"
    exit 0
  fi
done < versions.txt
echo "未登録の版です。上書きせず、以下の判定結果を共有してください。" >&2
echo "SHA-256 $raw" >&2
if [ "$raw" != "$normalized" ]; then echo "改行等の調整後 $normalized" >&2; fi
echo "bytes $(wc -c < "$target")" >&2
exit 1
