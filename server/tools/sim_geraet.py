#!/usr/bin/env python3
"""Simulierter ESP32 zum Ausprobieren ohne Drucker. Braucht nur Python 3.

  python3 tools/sim_geraet.py http://localhost:8080 GERÄTESCHLÜSSEL [--speichern ORDNER] [--dauer 72]
                              [--problem printer_unreachable] [--fehler [cartridge_missing]] [--einmal]
                              [--build 1] [--update-fehler rollback]

Ohne --speichern wird nichts auf die Festplatte geschrieben."""
import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("server"); ap.add_argument("key")
ap.add_argument("--speichern", type=Path, help="fertige Druckbilder hier ablegen")
ap.add_argument("--dauer", type=float, default=10, help="Druckdauer in Sekunden (echt: etwa 72)")
ap.add_argument("--problem", help="nicht bereit melden, z. B. printer_unreachable")
ap.add_argument("--fehler", nargs="?", const="battery_low", metavar="CODE", help="jeden Druck mit diesem Problem-Code abbrechen")
ap.add_argument("--einmal", action="store_true", help="nach einer Abfrage samt Druck beenden")
ap.add_argument("--build", type=int, default=1, help="installierter Firmware-Build")
ap.add_argument("--update-fehler", metavar="GRUND", help="Updates ablehnen, z. B. rollback")
a = ap.parse_args()
failed = None
PRINTER = {"name": "Kodak Instant-SIM", "temperature": 31, "battery": 80, "jobs_done": 18, "jobs_failed": 3}


def call(method, path, body=None, span=None):
    req = urllib.request.Request(a.server.rstrip("/") + "/api/device/v1" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + a.key, "Content-Type": "application/json"}
                                 | ({"Range": "bytes=%d-%d" % span} if span else {}))
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def run(job):
    def status(state, **kw):
        print("  ", state, kw or "")
        call("POST", f"/jobs/{job['id']}/status", {"state": state, "printer": PRINTER} | kw)

    print("Auftrag", job["id"], job["size"], "Byte")
    data = call("GET", f"/jobs/{job['id']}/image")
    if len(data) != job["size"] or hashlib.sha256(data).hexdigest() != job["sha256"]:
        return status("failed")
    if a.speichern:
        a.speichern.mkdir(parents=True, exist_ok=True)
        (a.speichern / f"{job['id']}.jpg").write_bytes(data)
    if a.fehler:
        PRINTER["jobs_failed"] += 1
        return status("failed", problem=a.fehler)
    status("printing")
    end = time.time() + a.dauer
    while time.time() < end:
        time.sleep(min(10, max(0, end - time.time())))
        status("printing")
    PRINTER["jobs_done"] += 1
    status("printed")


ende = False
while True:
    wait = 10
    try:
        r = json.loads(call("POST", "/poll", {"state": "not_ready" if a.problem else "ready", "problem": a.problem,
                                              "firmware": f"sim-{a.build}", "firmware_build": a.build,
                                              "update_failed": failed, "printer": PRINTER}))
        wait = r["poll_after"]
        if r["update"]:
            up = r["update"]
            data = b""
            while len(data) < up["size"]:  # in Stücken wie der ESP32, die Signatur prüft nur das echte Gerät
                data += call("GET", f"/firmware/{up['build']}", span=(len(data), len(data) + 65535))
            good = hashlib.sha256(data).hexdigest() == up["sha256"]
            reason = a.update_fehler or (None if good else "hash")
            print("Update auf Build", up["build"], "abgelehnt: " + reason if reason else "installiert")
            if reason:
                failed = {"build": up["build"], "reason": reason}
            else:
                a.build = up["build"]
            wait = 0
            if a.einmal:  # wie nach dem Neustart: einmal mit dem neuen Stand melden
                a.einmal = False; ende = True
                continue
        elif r["job"]:
            run(r["job"]); wait = 0
        elif r["hold"]:
            print("Warteschlange pausiert wegen eines Druckerproblems")
    except urllib.error.HTTPError as e:
        print("Server:", e.code, e.read().decode())
        if e.code == 401:
            raise SystemExit(1)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        print("Keine Verbindung:", e)
    if a.einmal or ende:
        break
    time.sleep(wait)
