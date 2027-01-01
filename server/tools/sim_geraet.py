#!/usr/bin/env python3
"""Simulierter ESP32 zum Ausprobieren ohne Drucker. Braucht nur Python 3.

  python3 tools/sim_geraet.py http://localhost:8080 GERÄTESCHLÜSSEL [--speichern ORDNER] [--dauer 72]
                              [--problem paper_empty] [--fehler] [--einmal]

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
ap.add_argument("--problem", help="nicht bereit melden, z. B. paper_empty")
ap.add_argument("--fehler", action="store_true", help="jeden Druck mit battery_low abbrechen")
ap.add_argument("--einmal", action="store_true", help="nach einer Abfrage samt Druck beenden")
a = ap.parse_args()
PRINTER = {"name": "Kodak Instant-SIM", "temperature": 31}


def call(method, path, body=None):
    req = urllib.request.Request(a.server.rstrip("/") + "/api/device/v1" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + a.key, "Content-Type": "application/json"})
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
        return status("failed", problem="battery_low")
    status("printing")
    end = time.time() + a.dauer
    while time.time() < end:
        time.sleep(min(10, max(0, end - time.time())))
        status("printing")
    status("printed")


while True:
    wait = 10
    try:
        r = json.loads(call("POST", "/poll", {"state": "not_ready" if a.problem else "ready", "problem": a.problem,
                                              "firmware": "sim", "printer": PRINTER}))
        wait = r["poll_after"]
        if r["job"]:
            run(r["job"]); wait = 0
        elif r["hold"]:
            print("Wartet, bis das Foto entnommen ist")
    except urllib.error.HTTPError as e:
        print("Server:", e.code, e.read().decode())
        if e.code == 401:
            raise SystemExit(1)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        print("Keine Verbindung:", e)
    if a.einmal:
        break
    time.sleep(wait)
