import base64
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app import config, firmware

TOOL = Path(__file__).parents[1] / "tools" / "firmware_paket.py"


def binary(build, size=150_000):
    head = bytearray(b"\xe9" + bytes(23))
    return bytes(head) + b"PRINTCHAT-BUILD:%d;\0" % build + os.urandom(size)


@pytest.fixture(scope="module")
def make(tmp_path_factory):
    """Erzeugt Pakete mit dem echten Werkzeug."""
    home = tmp_path_factory.mktemp("laptop")
    env = os.environ | {"PRINTCHAT_SCHLUESSEL_PASSWORT": "test-passwort"}

    def run(*args, key="a.pem"):
        return subprocess.run([sys.executable, TOOL, "--schluessel", home / key, *args], env=env, capture_output=True, text=True)

    def pack(build, key="a.pem"):
        if not (home / key).exists():
            assert run("schluessel", key=key).returncode == 0
        (home / "fw.bin").write_bytes(binary(build))
        r = run("paket", str(home / "fw.bin"), f"0.{build}.0", key=key)
        assert r.returncode == 0, r.stderr
        return (home / f"printchat-{build}.pcfw").read_bytes()

    pack.run, pack.home = run, home
    return pack


def upload(w, blob):
    return w.admin.post("/api/admin/firmware", json={"package": base64.b64encode(blob).decode()})


def release(w, build, who="Jana"):
    return w.admin.post(f"/api/admin/users/{w.ids[who]}/update", json={"build": build})


def jana(w):
    return next(u for u in w.admin.get("/api/admin/users").json() if u["name"] == "Jana")


def test_release_download_and_success(w, make):
    w.poll(firmware="0.1.0", firmware_build=1)
    assert upload(w, make(2)).json() == {"build": 2, "version": "0.2.0"}
    assert w.poll(firmware_build=1)["update"] is None  # nichts ohne Freigabe
    assert w.dev("GET", "/firmware/2").status_code == 410
    assert release(w, 2).status_code == 200
    w.send()
    r = w.poll(firmware_build=1)
    assert r["job"] is None and r["update"]["build"] == 2  # Update geht vor
    up = r["update"]
    data = w.dev("GET", "/firmware/2").content
    part = w.admin.get("/api/device/v1/firmware/2", headers={"Authorization": "Bearer " + w.key, "Range": "bytes=100-4195"})
    assert part.status_code == 206 and part.content == data[100:4196] and part.headers["content-range"] == f"bytes 100-4195/{up['size']}"
    # Prüfung wie im ESP32, nur mit dem eingebauten öffentlichen Schlüssel
    pem = serialization.load_pem_private_key((make.home / "a.pem").read_bytes(), b"test-passwort").public_key()
    assert len(data) == up["size"] and hashlib.sha256(data).hexdigest() == up["sha256"]
    pem.verify(base64.b64decode(up["signature"]), f"printchat-fw\n2\n{up['size']}\n{up['sha256']}\n".encode(), ec.ECDSA(hashes.SHA256()))
    r = w.poll(firmware="0.2.0", firmware_build=2)
    assert r["update"] is None and r["job"]
    assert jana(w)["update"] is None and jana(w)["firmware"] == {"firmware": "0.2.0", "build": 2}


def test_failed_update_stops_and_printing_goes_on(w, make):
    w.poll(firmware_build=1); upload(w, make(2)); release(w, 2); w.send()
    assert w.poll(firmware_build=1)["update"]
    r = w.poll(firmware_build=1, update_failed={"build": 2, "reason": "rollback"})
    assert r["update"] is None and r["job"]
    assert jana(w)["update"] == {"build": 2, "error": "rollback"}
    w.report(r["job"], "printed")
    assert w.poll(firmware_build=1)["update"] is None
    old = {"build": 2, "reason": "rollback"}
    release(w, 2)  # erneut freigegeben: ein neuer Versuch trotz alter Meldung
    assert w.poll(firmware_build=1, update_failed=old)["update"]["build"] == 2
    assert w.poll(firmware_build=1, update_failed=old)["update"] is None
    upload(w, make(3)); release(w, 3)  # alte Fehlmeldung betrifft Build 3 nicht
    assert w.poll(firmware_build=1, update_failed={"build": 2, "reason": "rollback"})["update"]["build"] == 3


def test_silent_device_does_not_loop_forever(w, make):
    w.poll(firmware_build=1); upload(w, make(2)); release(w, 2); w.send()
    for _ in range(firmware.MAX_OFFERS):
        assert w.poll(firmware_build=1)["update"]
    assert w.poll(firmware_build=1)["job"]
    assert jana(w)["update"]["error"] == "no_answer"


def test_no_update_while_printing(w, make):
    w.poll(firmware_build=1); w.send(); job = w.poll(firmware_build=1)["job"]
    upload(w, make(2)); release(w, 2); w.report(job, "printing")
    assert w.poll("busy", firmware_build=1)["update"] is None
    assert w.report(job, "printed").status_code == 200
    assert w.poll("not_ready", firmware_build=1, problem="printer_unreachable")["update"]


def test_release_rules(w, make):
    upload(w, make(2))
    assert release(w, 2).status_code == 409  # Gerät hat noch keinen Build gemeldet
    w.poll(firmware_build=2)
    assert release(w, 2).status_code == 409  # läuft schon
    assert release(w, 9).status_code == 404 and release(w, 2, "Tom").status_code == 404
    w.poll(firmware_build=1); release(w, 2)
    assert w.admin.delete("/api/admin/firmware/2").status_code == 200
    assert w.poll(firmware_build=1)["update"] is None
    upload(w, make(2)); release(w, 2); release(w, None)
    assert w.poll(firmware_build=1)["update"] is None
    for m, p in (("GET", "/api/admin/firmware"), ("POST", "/api/admin/firmware"), ("DELETE", "/api/admin/firmware/2"),
                 ("POST", f"/api/admin/users/{w.ids['Jana']}/update")):
        assert w.users["Jana"].request(m, p, json={}).status_code == 403


def test_bad_packages_are_rejected(w, make):
    good = make(5)
    assert upload(w, good[:-1] + bytes([good[-1] ^ 1])).status_code == 422
    assert upload(w, good.replace(b'"build": 5', b'"build": 6')).status_code == 422
    assert upload(w, b"irgendwas").status_code == 422
    assert upload(w, good).status_code == 200 and upload(w, good).status_code == 409
    assert upload(w, make(6, key="b.pem")).status_code == 409  # fremder Schlüssel
    (make.home / "x.bin").write_bytes(b"\xe9" + bytes(5000))
    assert make.run("paket", str(make.home / "x.bin"), "1").returncode != 0  # Build-Kennung fehlt
    assert make.run("schluessel").returncode != 0  # überschreibt nie


def test_settings_and_compatibility(w):
    r = w.poll(unbekanntes_feld=1, printer={"neu": 2})  # neuere Geräte dürfen mehr schicken
    assert r["settings"] == config.DEVICE_SETTINGS and r["poll_after"] == 10 and r["update"] is None
    out = subprocess.run([sys.executable, "-c", "from app import config as c; print(c.POLL_SECONDS, c.DEVICE_SETTINGS['packet_gap_ms'])"],
                         env=os.environ | {"POLL_SECONDS": "9999", "PACKET_GAP_MS": ""}, capture_output=True, text=True)
    assert out.stdout.split() == ["300", "20"]
