#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One launchd tick. Python 2.7 / 3.x, macOS exhibition account only."""
from __future__ import print_function
import datetime
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
try:
    from http.client import HTTPConnection
except ImportError:
    from httplib import HTTPConnection

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(ROOT, "settings.json")
STATE = os.path.join(ROOT, "history.json")
PAUSE = os.path.join(ROOT, "disabled")
LOG = os.path.expanduser("~/Library/Logs/syncexhibition-watchdog.log")
ACTIONS = ("reload", "restart")
try:
    INTS = (int, long)
except NameError:
    INTS = (int,)


def write_json(path, value):
    with open(path + ".tmp", "w") as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.rename(path + ".tmp", path)


def read_json(path):
    with open(path) as f:
        return json.load(f)


def log(message):
    if os.path.exists(LOG) and os.path.getsize(LOG) > 1024*1024:
        os.rename(LOG, LOG+".1")
    with open(LOG, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")


def request(config, report=None):
    # No proxies or redirects. Only the configured LAN server is contacted.
    conn = HTTPConnection(config["host"], timeout=4)
    try:
        if report is None:
            conn.request("GET", "/state", headers={"Cache-Control": "no-cache"})
        else:
            conn.request("POST", "/clientlog", json.dumps(report), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("HTTP %d" % response.status)
        return json.loads(response.read(2097152).decode("utf8"))
    finally:
        conn.close()


def permitted(config, local, pause_file=None):
    if os.path.exists(pause_file or PAUSE):
        return "disabled"
    minute = local.hour*60 + local.minute
    # Leave room for the kiosk launcher's own connection retries before shutdown.
    if (local.isoweekday() not in config["days"] or
            not config["start"] <= minute < config["end"]-3):
        return "outside"
    return None


def observation(data, panel):
    now, epoch, content = data["now"], data["watchdogEpoch"], data["content"]
    clients = data["clients"]
    if (type(now) not in INTS or type(epoch) not in INTS or not 0 < epoch <= now
            or content not in ("christmas", "aquarium", "aquarium-camera")
            or not isinstance(clients, dict)):
        raise ValueError("invalid state")
    beat = clients.get(str(panel), {}).get("heartbeatAt", 0)
    if type(beat) not in INTS or not 0 <= beat <= now:
        raise ValueError("invalid heartbeat")
    return now, [epoch, content], beat


def decide(history, sample, local_time, blocked):
    # Retain the rolling limits across restarts, maintenance and network failures.
    for name in ACTIONS:
        history[name] = [t for t in history.get(name, []) if local_time-t < 3600]
    if blocked or sample is None:
        history.pop("window", None)
        return blocked or "offline", 0
    now, epoch, beat = sample
    window = history.get("window", {})
    if (window.get("epoch") != epoch or not 0 <= now-window["last"] <= 90000 or
            not 0 <= local_time-window["local"] <= 90):
        window = history["window"] = dict(epoch=epoch, start=now)
    window.update(last=now, local=local_time)
    stale = int(min(86400, (now-(beat or window["start"]))//1000))
    if beat and now-beat < 180000:
        if window.pop("pending", None):
            outage = int(min(86400, max(0, beat-window.pop("lost"))//1000))
            return "recovered", outage
        window.pop("lost", None)
        return "watching", stale
    if window.get("pending"):
        stale = int(min(86400, (now-window["lost"])//1000))
    if now-window["start"] < 180000 or now-epoch[0] < 180000:
        return "grace", stale
    if len(history["restart"]) >= 3:
        return "limited", stale
    if window.get("pending") == "reload":
        return ("restart" if now-window["attempt"] >= 60000 else "grace"), stale
    if len(history["reload"]) >= 3:
        return "limited", stale
    window.setdefault("lost", beat or window["start"])
    return "reload", stale


def reserve(history, action, now, local_time):
    # Persist before invoking Chrome, including failed attempts.
    history[action].append(local_time)
    window = history["window"]
    window.update(pending=action, attempt=now)
    if action == "restart":
        window["start"] = now


def invoke(action, config):
    if sys.platform != "darwin":
        raise RuntimeError("requires macOS")
    if action == "reload":
        command = ["/usr/bin/osascript", os.path.join(ROOT, "reload.applescript"), config["url"]]
        limit = 12
    else:
        command = ["/bin/zsh", os.path.join(ROOT, "kiosk.zsh")]
        limit = 140
    proc = subprocess.Popen(command, preexec_fn=os.setsid)
    for _ in range(limit*4):
        if proc.poll() is not None:
            return proc.returncode == 0
        time.sleep(.25)
    os.killpg(proc.pid, signal.SIGTERM)
    return False


# The same launchd job and interpreter as reload. No URLs or tab contents leave Chrome.
PROBE_SCRIPT = """
if application "Google Chrome" is not running then return "closed"
try
    with timeout of 40 seconds
        tell application "Google Chrome" to count windows
    end timeout
    return "allowed"
on error errText number errNum
    if errNum is -1743 then return "denied"
    if errNum is -1744 then return "denied"
    if errNum is -600 then return "closed"
    if errNum is -1712 then return "timeout"
    return "failed"
end try
"""


def probe_chrome():
    proc = subprocess.Popen(["/usr/bin/osascript", "-e", PROBE_SCRIPT],
                            stdout=subprocess.PIPE, preexec_fn=os.setsid)
    for _ in range(180):
        if proc.poll() is not None:
            result = proc.communicate()[0].strip().decode("ascii")
            if not proc.returncode and result in ("allowed","denied","closed","timeout"):
                return str(result)
            return "failed"
        time.sleep(.25)
    proc.kill()
    proc.communicate()
    return "timeout"


def permission_tick():
    path = os.path.join(ROOT, "permission-request.json")
    if not os.path.isfile(path):
        return False
    try:
        data = read_json(path)
        os.unlink(path)
        if not 0 <= time.time()-data["at"] <= 40:
            return False
        token = data["token"]
    except (IOError, OSError, KeyError, TypeError, ValueError):
        return False
    try:
        result = probe_chrome()
    except (OSError, ValueError):
        result = "failed"
    write_json(os.path.join(ROOT, "permission-result.json"), dict(token=token, result=result))
    log("chrome-permission=%s" % result)
    return True


def tick(config, history):
    panel = config["panel"]
    def check():
        try:
            sample = observation(request(config), panel)
        except Exception as e:
            log("panel=%d state unavailable %s" % (panel, type(e).__name__))
            sample = None
        event, delay = decide(history, sample, int(time.time()), permitted(config, datetime.datetime.now()))
        return event, delay, sample
    event, delay, sample = check()
    if event in ACTIONS:
        # Stagger all six panels. A new heartbeat or switch cancels the operation.
        time.sleep(panel*2)
        if permission_tick():
            return
        current, delay, sample = check()
        if current != event:
            event = current if current not in ACTIONS else "grace"
        else:
            reserve(history, event, sample[0], int(time.time()))
            write_json(STATE, history)
            log("panel=%d request=%s stale=%ds" % (panel, event, delay))
            try:
                ok = invoke(event, config)
            except Exception as e:
                log("action unavailable %s" % type(e).__name__)
                ok = False
            if not ok:
                event += "-failed"
    if history.get("event") != event or event in ACTIONS:
        log("panel=%d event=%s stale=%ds restarts=%d" %
            (panel, event, delay, len(history["restart"])))
    history["event"] = event
    write_json(STATE, history)
    if sample is not None:
        request(config, dict(type="external-watchdog", panel=panel, event=event,
                             staleSeconds=delay, restarts=len(history["restart"])))


def main():
    os.umask(0o077)
    config = read_json(CONFIG)
    if sys.argv[1:] == ["check"]:
        sample = observation(request(config), config["panel"])
        print("panel=%d url=%s status=%s heartbeatAgeSec=%s" %
              (config["panel"], config["url"], permitted(config, datetime.datetime.now()) or "enabled",
               (sample[0]-sample[2])//1000 if sample[2] else "missing"))
        return
    if sys.argv[1:] != ["tick"]:
        raise ValueError("use check or tick")
    with open(os.path.join(ROOT, "lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if permission_tick():
            return
        history = read_json(STATE) if os.path.exists(STATE) else {}
        tick(config, history)


if __name__ == "__main__":
    main()
