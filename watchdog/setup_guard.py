# -*- coding: utf-8 -*-
"""Install a separate user LaunchAgent. Never modify the server agent or Automator."""
from __future__ import print_function
import datetime
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time

import guard

LABEL = "com.kobashi.syncexhibition.watchdog"
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
DEST = os.path.join(HOME, "Library", "Application Support", LABEL)
PLIST = os.path.join(HOME, "Library", "LaunchAgents", LABEL+".plist")
HOST = "192.168.211.4:8000"


def minutes(value):
    if not re.match(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$", value):
        raise ValueError("expected HH:MM")
    h, m = map(int, value.split(":"))
    return h*60+m


def settings(panel, start, end, days):
    if panel not in list("123456") or not re.match("^[1-7]+$", days):
        raise ValueError("panel 1-6, weekdays 1-7")
    start, end = minutes(start), minutes(end)
    if end-start < 6:
        raise ValueError("invalid window")
    return dict(panel=int(panel), start=start, end=end, days=list(map(int, days)),
                host=HOST, url="http://%s/?panel=%s&bezel=80" % (HOST, panel))


def kiosk(config):
    server = config["panel"] == 1
    name = "chrome-kiosk-v3-server.zsh" if server else "chrome-kiosk-v3.zsh"
    template = os.path.join(HERE, "..", name)
    if not os.path.isfile(template):
        raise ValueError("ZIP直下の %s がありません。watchdog フォルダを含むZIP全体を再展開してください。" % name)
    with open(template, "rb") as f:
        script = f.read()
    if server:
        boot = os.path.join(HOME, "sync-exhibition", "boot.html")
        if not os.path.isfile(boot):
            raise ValueError("台1の起動ページがありません。展示ユーザーと設置場所を確認してください " + boot)
        with open(boot, "rb") as f:
            if config["url"].encode("ascii") not in f.read():
                raise ValueError("boot.html の TARGET を確認してください。期待するURL " + config["url"])
    else:
        if script.count(b'URL="https://example.com"') != 1:
            raise ValueError("expected the original kiosk template")
        script = script.replace(b'https://example.com', config["url"].encode("ascii"))
    return script


def agent():
    return dict(Label=LABEL, RunAtLoad=True, StartInterval=30,
                ProgramArguments=[sys.executable, "-B", os.path.join(DEST, "guard.py"), "tick"],
                StandardErrorPath=guard.LOG, StandardOutPath=guard.LOG)


def unload():
    if os.path.isfile(PLIST):
        if subprocess.call(["/bin/launchctl", "list", LABEL], stdout=subprocess.PIPE) == 0:
            subprocess.check_call(["/bin/launchctl", "unload", PLIST])


def server_check(config):
    try:
        data = guard.request(config)
    except Exception as e:
        raise ValueError("台1の http://%s/state に接続できません。同期サーバとLANを確認してください (%s)" %
                         (config["host"], type(e).__name__))
    if not isinstance(data, dict) or "watchdogEpoch" not in data:
        raise ValueError("稼働中のサーバが番犬未対応です (watchdogEpoch なし)。台1の sync-server.py の更新と同期サーバ再起動を確認してください。")
    return guard.observation(data, config["panel"])


def check(panel=None):
    # Do not run guard.py from an incomplete installation or trigger recovery.
    path = os.path.join(DEST, "settings.json")
    saved = guard.read_json(path) if os.path.isfile(path) else None
    if saved and panel and str(saved["panel"]) != panel:
        raise ValueError("指定台と既存設定が異なります。登録済みの台番号 %s" % saved["panel"])
    number = str(saved["panel"]) if saved else panel
    print("確認先", DEST)
    missing = [name for name in ("guard.py", "settings.json", "kiosk.zsh", "reload.applescript")
               if not os.path.isfile(os.path.join(DEST, name))]
    if missing:
        print("未導入または導入途中。インストール先に不足", ", ".join(missing))
    # The default panel is used only to probe the server schema, never to install.
    config = saved or settings(number or "1", "00:00", "23:59", "1234567")
    if number:
        kiosk(config)
        print("起動ファイル確認済み", config["url"])
    now, _, beat = server_check(config)
    print("同期サーバは番犬対応済み", config["host"])
    if number:
        print("panel=%d heartbeatAgeSec=%s" % (config["panel"], (now-beat)//1000 if beat else "missing"))
    if missing or not os.path.isfile(PLIST):
        raise ValueError("展示用のログインユーザーで install を実行してください。書式 bash watchdog/install.sh install %s HH:MM HH:MM 曜日" % (number or "台番号"))
    if subprocess.call(["/bin/launchctl", "list", LABEL], stdout=subprocess.PIPE) != 0:
        raise ValueError("番犬のLaunchAgentが未登録です。同じ設定で install を再実行してください。")
    status = guard.permitted(config, datetime.datetime.now(), os.path.join(DEST, "disabled"))
    print("LaunchAgent 登録済み status=%s" % (status or "enabled"))
    mode = {None:"監視時間内", "outside":"時間外", "disabled":"保守中"}[status]
    heart = "心拍受信から%d秒" % ((now-beat)//1000) if beat else "心拍未着"
    return "登録済み　%s　%s" % (mode, heart)


def install(config):
    script = kiosk(config)
    server_check(config)
    for path in (DEST, os.path.dirname(PLIST), os.path.dirname(guard.LOG)):
        if not os.path.isdir(path):
            os.makedirs(path)
    unload()
    for name in ("guard.py", "reload.applescript"):
        shutil.copyfile(os.path.join(HERE, name), os.path.join(DEST, name))
    with open(os.path.join(DEST, "kiosk.zsh"), "wb") as f:
        f.write(script)
    guard.write_json(os.path.join(DEST, "settings.json"), config)
    # Reinstallation starts a fresh observation window but never clears rate limits.
    path = os.path.join(DEST, "history.json")
    if os.path.isfile(path):
        history = guard.read_json(path)
        history.pop("window", None)
        guard.write_json(path, history)
    if hasattr(plistlib, "dump"):
        with open(PLIST, "wb") as f:
            plistlib.dump(agent(), f)
    else:
        plistlib.writePlist(agent(), PLIST)
    subprocess.check_call(["/bin/launchctl", "load", PLIST])
    print("Installed:", config["url"])
    print("Log:", guard.LOG)


PERMISSION_HELP = {
    "allowed": "許可済み　番犬からGoogle Chromeを操作できます。",
    "closed": "未確認　Google Chromeを開いてから再確認してください。",
    "denied": "未許可　システム環境設定 → セキュリティとプライバシー → プライバシー → オートメーションで、要求元（Pythonなど）のGoogle Chromeをオンにして再確認してください。",
    "failed": "確認失敗　番犬の登録状態とログを確認して再試行してください。",
    "timeout": "時間切れ　許可画面が隠れていないか確認し、再試行してください。",
    "update": "旧版または未設置です。「設置・設定変更」で保存済みの設定を選んで設置してください。"
}


def permission():
    import uuid
    worker = os.path.join(DEST, "guard.py")
    if not os.path.isfile(PLIST) or not os.path.isfile(worker):
        return "update"
    with open(worker, "rb") as f:
        if b"def permission_tick(" not in f.read():
            return "update"
    if subprocess.call(["/bin/launchctl", "list", LABEL], stdout=subprocess.PIPE):
        return "failed"
    token = uuid.uuid4().hex
    path = os.path.join(DEST, "permission-request.json")
    result = os.path.join(DEST, "permission-result.json")
    guard.write_json(path, dict(at=time.time(), token=token))
    # A running tick may be busy. The 30-second timer is a fallback.
    subprocess.call(["/bin/launchctl", "start", LABEL])
    for _ in range(360):
        if os.path.isfile(result):
            reply = guard.read_json(result)
            if reply.get("token") == token:
                return reply["result"]
        time.sleep(.25)
    return "timeout"


def permission_message():
    print("Google Chromeの操作を求められたら許可してください。最大90秒かかります。")
    sys.stdout.flush()
    result = permission()
    message = PERMISSION_HELP.get(result, PERMISSION_HELP["failed"])
    print(message)
    return message


def main(args):
    os.umask(0o077)
    paused = os.path.join(DEST, "disabled")
    if args == ["menu"]:
        import menu
        menu.open_menu(sys.modules[__name__])
    elif len(args) == 5 and args[0] == "install":
        install(settings(*args[1:]))
        permission_message()
    elif args == ["permission"]:
        permission_message()
    elif args == ["check"] or (len(args) == 2 and args[0] == "check"):
        check(args[1] if len(args) == 2 else None)
    elif args == ["pause"]:
        with open(paused, "a"):
            pass
    elif args == ["resume"]:
        if os.path.isfile(paused):
            os.unlink(paused)
    elif args == ["uninstall"]:
        if not os.path.isfile(PLIST):
            print("登録はありません。")
            return
        unload()
        os.unlink(PLIST)
        # Removal works offline and with older servers that lack this event.
        try:
            saved = guard.read_json(os.path.join(DEST, "settings.json"))
            history = os.path.join(DEST, "history.json")
            attempts = guard.read_json(history).get("restart", []) if os.path.isfile(history) else []
            guard.request(saved, dict(type="external-watchdog", panel=saved["panel"],
                          event="uninstalled", staleSeconds=0,
                          restarts=sum(time.time()-t < 3600 for t in attempts)))
        except Exception as e:
            print("登録解除の通知を送れませんでした", type(e).__name__)
        print("Agent removed. Settings and logs retained.")
    else:
        sys.exit("bash watchdog/install.sh menu | install PANEL HH:MM HH:MM DAYS | permission | check | pause | resume | uninstall")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (IOError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        print("確認が必要です", str(e), file=sys.stderr)
        sys.exit(1)
