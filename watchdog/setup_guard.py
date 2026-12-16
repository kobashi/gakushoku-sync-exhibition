# -*- coding: utf-8 -*-
"""Install a separate user LaunchAgent. Never modify the server agent or Automator."""
from __future__ import print_function
import os
import plistlib
import re
import shutil
import subprocess
import sys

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
    with open(os.path.join(HERE, "..", name), "rb") as f:
        script = f.read()
    if server:
        with open(os.path.join(HOME, "sync-exhibition", "boot.html"), "rb") as f:
            if config["url"].encode("ascii") not in f.read():
                raise ValueError("check boot.html TARGET for panel 1")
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


def install(config):
    script = kiosk(config)
    guard.observation(guard.request(config), config["panel"])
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


def main(args):
    os.umask(0o077)
    paused = os.path.join(DEST, "disabled")
    if len(args) == 5 and args[0] == "install":
        install(settings(*args[1:]))
    elif args == ["check"]:
        subprocess.check_call([sys.executable, "-B", os.path.join(DEST, "guard.py"), "check"])
    elif args == ["pause"]:
        with open(paused, "a"):
            pass
    elif args == ["resume"]:
        if os.path.isfile(paused):
            os.unlink(paused)
    elif args == ["uninstall"]:
        unload()
        if os.path.isfile(PLIST):
            os.unlink(PLIST)
        print("Agent removed. Settings and logs retained.")
    else:
        sys.exit("bash watchdog/install.sh install PANEL HH:MM HH:MM DAYS | check | pause | resume | uninstall")


if __name__ == "__main__":
    main(sys.argv[1:])
