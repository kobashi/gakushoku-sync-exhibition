#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! /bin/bash watchdog/install.sh menu; then
  echo "設定を完了できませんでした。上の表示をご確認ください。"
  read -r -p "Returnで終了します。"
  exit 1
fi
