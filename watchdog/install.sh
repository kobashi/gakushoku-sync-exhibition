#!/bin/bash
# Run as the logged-in exhibition user (never with sudo).
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ] || [ "$(id -u)" = 0 ]; then
  echo "展示用Macのログインユーザーで実行してください（sudo不要）。" >&2
  exit 1
fi
for file in guard.py setup_guard.py reload.applescript; do
  if [ ! -r "$file" ]; then
    echo "展開先に watchdog/$file がありません。ZIP一式を別フォルダに展開してください。" >&2
    exit 1
  fi
done
for python in /usr/local/bin/python3 /usr/bin/python /usr/bin/python3; do
  if [ -x "$python" ] && "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (2,7) else 1)' 2>/dev/null; then
    exec "$python" -B setup_guard.py "$@"
  fi
done
echo "Python 2.7 または 3.x が必要です。" >&2
exit 1
