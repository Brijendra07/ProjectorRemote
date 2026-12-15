"""Takes portfolio screenshots on an Android emulator using made-up demo data only.

Run by .github/workflows/screenshots.yml:  python3 tools/screenshots/capture.py
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import glob
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = os.environ["APP"]  # serverpulse | daybook | projectorremote
PKG = "com.brijendra." + APP
OUT = "shots"
NOW = int(time.time())
DAY = 86400


def adb(*args, check=True):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=180)
    if check and r.returncode:
        sys.exit("adb %s failed: %s" % (" ".join(args), r.stderr.decode(errors="replace")))
    return r.stdout


def sh(cmd, check=True):
    return adb("shell", cmd, check=check)


def put(rel, text):
    """Writes a file into the debug app's private folder."""
    with open("/tmp/seed", "w") as f:
        f.write(text)
    adb("push", "/tmp/seed", "/data/local/tmp/seed")
    sh("chmod 644 /data/local/tmp/seed")
    sh("run-as %s mkdir -p %s" % (PKG, os.path.dirname(rel)))
    sh("run-as %s cp /data/local/tmp/seed %s" % (PKG, rel))


def xml(entries):
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    rows = []
    for k, v in entries.items():
        if isinstance(v, bool):
            rows.append('<boolean name="%s" value="%s" />' % (k, str(v).lower()))
        else:
            rows.append('<string name="%s">%s</string>' % (k, esc(v)))
    return "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>%s</map>\n" % "".join(rows)


def find(label):
    for _ in range(3):
        sh("rm -f /sdcard/u.xml", check=False)
        sh("uiautomator dump /sdcard/u.xml", check=False)
        dump = sh("cat /sdcard/u.xml", check=False).decode(errors="replace")
        for node in re.findall(r"<node [^>]*>", dump):
            if 'text="%s"' % label in node or 'content-desc="%s"' % label in node:
                m = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
                a, b, c, d = map(int, m.groups())
                found.append(((a + c) // 2, (b + d) // 2))
        if found:
            # bottom-most match: tab bar labels win over headings with the same word
            best = max(found, key=lambda p: p[1])
            found.clear()
            return best
        time.sleep(2)
    return None


found = []


def tap(label):
    p = find(label)
    if not p:
        sys.exit("could not find '%s' on screen" % label)
    sh("input tap %d %d" % p)
    time.sleep(2.5)


def shot(name):
    with open("%s/%s.png" % (OUT, name), "wb") as f:
        f.write(adb("exec-out", "screencap", "-p"))


def scroll():
    sh("input swipe 540 1800 540 600 600")
    time.sleep(2)


# ------------------------------------------------------------------ ServerPulse

def pulse_status():
    def container(service, project, status="Up 6 days (healthy)"):
        return {"name": "demo-" + service, "project": project, "service": service, "image": "demo/" + service,
                "state": "running", "status": status, "health": "healthy", "restarts": 0}

    def probe(pid, name, ms, public):
        return {"id": pid, "name": name, "group": "web", "public": public, "ok": True, "code": 200, "ms": ms}

    return {
        "name": "Home Server", "hostname": "home-lab", "agent": "1.1", "time": NOW,
        "system": {
            "os": "Ubuntu 24.04 LTS", "kernel": "6.8.0", "uptime": 12 * DAY + 5 * 3600, "load": [0.62, 0.55, 0.49],
            "cores": 8, "cpu": 17, "memory": {"total": 16 * 2**30, "available": 9 * 2**30, "used_pct": 44},
            "disk": {"total": 512 * 10**9, "free": 301 * 10**9, "used_pct": 41}, "temp": 48,
            "power": {"on_ac": True, "battery": {"percent": 96, "status": "Charging", "health": 91}},
            "updates": {"count": 0, "security": 0},
            "facts": {"disks": [{"name": "nvme0", "model": "NVMe SSD 512 GB", "passed": True, "reallocated": 0,
                                 "pending": 0, "power_on_hours": 9000, "temp": 41}]},
        },
        "groups": {"web": "Website", "photos": "Family Photos", "cloud": "Cloud & Monitoring"},
        "containers": [container("website", "web"), container("database", "web"), container("photo-server", "photos"),
                       container("photo-ml", "photos"), container("files", "cloud"), container("uptime-monitor", "cloud"),
                       container("tunnel", "cloud")],
        "probes": [probe("w", "Website", 84, True), probe("p", "photos.example.com", 132, True),
                   probe("c", "cloud.example.com", 118, True), probe("lw", "Website", 6, False),
                   probe("li", "Photo library", 21, False), probe("ln", "File cloud", 34, False)],
        "backups": [{"id": "b1", "name": "Cloud and monitoring backup", "ok": True, "last": NOW - 5 * 3600,
                     "detail": "2.4 GB"},
                    {"id": "b2", "name": "Workspace archive", "ok": True, "last": NOW - 20 * 3600}],
        "alerts": [],
        "power_events": [{"start": NOW - 3 * DAY, "end": NOW - 3 * DAY + 1500, "min_battery": 71}],
    }


def pulse_samples():
    import math
    out = []
    for i in range(289):
        t = NOW - DAY + i * 300
        out.append([t, round(18 + 12 * math.sin(i / 17) + (i * 7 % 9), 1), round(44 + 6 * math.sin(i / 41), 1),
                    round(47 + 5 * math.sin(i / 23), 1), 96, True])
    out[-1][1:3] = [17, 44]
    return {"samples": out}


class Agent(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/status":
            body = pulse_status()
        elif path == "/history":
            body = pulse_samples()
        else:
            body = {"app": "ServerPulse", "name": "Home Server", "pairing": False}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def run_serverpulse():
    server = ThreadingHTTPServer(("0.0.0.0", 9810), Agent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hist = "\n".join([
        "14 Dec, 21:10|resolved|Power is back|Ran on battery for 25 min",
        "14 Dec, 20:45|warning|Power cut|Server switched to battery",
        "11 Dec, 09:02|resolved|File cloud is responding again",
        "11 Dec, 08:57|critical|File cloud is not responding|Timed out",
    ])
    put("shared_prefs/pulse.xml", xml({"lan": "http://10.0.2.2:9810", "token": "demo", "name": "Home Server",
                                       "monitor": False, "history": hist}))
    start(8)
    shot("1-overview")
    scroll()
    shot("2-power-and-backups")
    tap("Services")
    shot("3-services")
    tap("Alerts")
    shot("4-alerts")


# ------------------------------------------------------------------ Daybook

def item(i, kind, text, amount=None, category=None, due=None, done=False, **data):
    ms = (NOW - 3600 + i) * 1000
    return {"id": "demo-%d" % i, "kind": kind, "text": text, "amount": amount, "category": category, "due": due,
            "repeat": None, "done": done, "created": ms, "updated": ms, "deleted": False, "data": data}


def daybook_items():
    midnight = NOW - (NOW + 19800) % DAY
    at = lambda days, hour=8: int((midnight + days * DAY + hour * 3600) * 1000)
    items = []
    add = lambda *a, **k: items.append(item(len(items), *a, **k))
    add("todo", "Send project update to client", due=at(0, 17), project="Work", prio=3)
    add("todo", "Pay electricity bill", due=at(0, 20), project="Home", prio=2)
    add("todo", "Morning walk", due=at(1, 7), project="Health")
    add("todo", "Plan weekend trip", due=at(3, 11), project="Personal",
        subs=[{"t": "Book train", "d": True}, {"t": "Pick a hotel", "d": False}])
    add("todo", "Renew domain", due=at(9, 10), project="Work")
    add("todo", "Back up photos", done=True)
    add("account", "Cash", type="cash", opening=3000)
    add("account", "UPI", type="upi", opening=18000)
    add("account", "Bank", type="bank", opening=52000)
    bank, upi, cash = "demo-8", "demo-7", "demo-6"
    add("expense", "Freelance payment", 24000, "Freelance", at(0), type="income", account=bank)
    for text, amt, cat, acc, ago in [("Groceries", 1450, "Groceries", upi, 0), ("Petrol", 600, "Fuel", upi, 0),
                                     ("Tea and snacks", 120, "Food", cash, 0), ("Internet bill", 799, "Bills", bank, 1),
                                     ("Dinner out", 860, "Food", upi, 2), ("Sketchbook", 450, "Art", cash, 3),
                                     ("Bus pass", 900, "Transport", upi, 5)]:
        add("expense", text, amt, cat, at(-ago), type="expense", account=acc)
    add("budget", "", 20000, "")
    add("budget", "Food", 4000, "Food")
    add("recurring", "House rent", 8000, "Home", at(12), type="expense", every="month", account=bank)
    for text, sec, qty, done in [("Tomato", "Vegetables", "1 kg", False), ("Spinach", "Vegetables", "", False),
                                 ("Milk", "Dairy & eggs", "2 L", False), ("Eggs", "Dairy & eggs", "12", False),
                                 ("Atta", "Grains & atta", "5 kg", False), ("Tea", "Masala & oil", "", True),
                                 ("Soap", "Household", "3", False)]:
        add("shop", text, done=done, section=sec, qty=qty, list="")
    add("note", "- [x] Charger\n- [x] Tickets\n- [ ] Camera\n- [ ] Water bottle", title="Trip packing", pinned=True, color=1)
    add("note", "Show one project per week.\nWrite down what worked.", title="Portfolio ideas", color=3)
    add("note", "Paneer, capsicum, onion, curd. Marinate for 30 minutes.", title="Paneer tikka", color=5)
    add("note", "Read 20 pages before bed.", title="Habits", color=2)
    return items


class Sync(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        data = json.dumps({"items": [], "cursor": 1, "more": False}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST

    def log_message(self, *a):
        pass


def run_daybook():
    server = ThreadingHTTPServer(("0.0.0.0", 9820), Sync)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    put("shared_prefs/daybook.xml", xml({"lan": "http://10.0.2.2:9820", "token": "demo"}))
    put("files/items.json", json.dumps(daybook_items()))
    put("shared_prefs/ui.xml", xml({"skipped": True}))
    start(5)
    shot("1-todo")
    tap("Money")
    shot("2-money")
    scroll()
    shot("3-money-details")
    tap("Shopping")
    shot("4-shopping")
    tap("Notes")
    shot("5-notes")


# ------------------------------------------------------------------ Projector Remote

def run_projectorremote():
    put("shared_prefs/remote.xml", xml({"askedNotif": True, "favsV2": True, "name": "Living room"}))
    start(5)
    shot("1-remote")
    for n, label in enumerate(["Touchpad", "Keyboard", "Tools"], start=2):
        p = find(label)
        if p:
            sh("input tap %d %d" % p)
            time.sleep(2.5)
            shot("%d-%s" % (n, label.lower()))
        else:
            print("tab not found:", label)


def start(wait):
    sh("monkey -p %s -c android.intent.category.LAUNCHER 1" % PKG)
    time.sleep(wait + 6)


def main():
    os.makedirs(OUT, exist_ok=True)
    apk = sorted(glob.glob("app/build/outputs/apk/debug/*.apk"))[0]
    adb("install", "-r", "-g", apk)
    sh("cmd uimode night yes")
    sh("service call alarm 3 s16 Asia/Kolkata", check=False)
    # clean status bar
    sh("settings put global sysui_demo_allowed 1")
    for cmd in ["-e command clock -e hhmm 0930", "-e command battery -e level 100 -e plugged false",
                "-e command notifications -e visible false", "-e command network -e wifi show -e level 4"]:
        sh("am broadcast -a com.android.systemui.demo " + cmd)
    globals()["run_" + APP]()
    # list of visible words, so a missing or wrong screen is easy to spot
    print(sorted(os.listdir(OUT)))


main()
