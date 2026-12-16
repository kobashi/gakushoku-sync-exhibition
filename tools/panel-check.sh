#!/bin/sh
# 学食展示 iMac パフォーマンス確認（読み取り専用）
# 使い方: sh panel-check.sh
# 結果は画面表示・デスクトップへ保存・クリップボードへコピーされます。
# 台2と、比較用の健全な台（台3など）で同じように実行してください。

OUT="$HOME/Desktop/panel-check-$(hostname -s)-$(date +%Y%m%d-%H%M).txt"

{
  echo "=== panel-check ==="
  date
  echo "host: $(hostname)"
  sw_vers
  echo
  echo "--- hardware / memory ---"
  sysctl hw.memsize hw.ncpu hw.physicalcpu 2>/dev/null
  sysctl vm.swapusage 2>/dev/null
  uptime
  memory_pressure 2>/dev/null | grep -E "System-wide memory|free percentage|Pages free|Pages active|Pages inactive|Pages wired|Pages purgeable|Swapins|Swapouts" || true
  vm_stat 2>/dev/null | head -20
  echo
  echo "--- top CPU ---"
  top -l 1 -o cpu -n 12 2>/dev/null | head -25
  echo
  echo "--- top memory (ps aux -m) ---"
  ps aux -m 2>/dev/null | head -15 | cut -c1-220
  echo
  echo "--- Chrome ---"
  defaults read "/Applications/Google Chrome.app/Contents/Info" CFBundleShortVersionString 2>/dev/null | sed 's/^/Chrome version: /'
  echo "HardwareAccelerationModeEnabled policy/default:"
  defaults read com.google.Chrome HardwareAccelerationModeEnabled 2>/dev/null || echo "(not set)"
  echo "hardware_acceleration_mode in Chrome profile files:"
  grep -h -o '"hardware_acceleration_mode":{[^}]*}' \
    "$HOME/Library/Application Support/Google/Chrome/Local State" \
    "$HOME/Library/Application Support/Google/Chrome/Default/Preferences" 2>/dev/null \
    || echo "(not found in Local State / Default Preferences; chrome://gpu が確実)"
  echo "Chrome processes:"
  ps aux 2>/dev/null | grep -i "[G]oogle Chrome" | cut -c1-220
  echo
  echo "--- resident software / login items ---"
  launchctl list 2>/dev/null | grep -v "com.apple" || true
  osascript -e 'tell application "System Events" to get the name of every login item' 2>/dev/null || echo "(login items unavailable)"
  echo
  echo "--- disk ---"
  df -h /
  diskutil info disk0 2>/dev/null | grep -i "SMART" || echo "(SMART status unavailable)"
  echo
  echo "--- recent crash reports ---"
  ls -lt "$HOME/Library/Logs/DiagnosticReports/" 2>/dev/null | head -20
} | tee "$OUT"

pbcopy < "$OUT" 2>/dev/null && echo && echo "保存先: $OUT（クリップボードにもコピー済み）"
