import base64
import hashlib
import io

import pytest
from PIL import Image

from app import config, imaging, security
from conftest import jpeg


def test_full_print_deletes_image(w):
    assert w.send().status_code == 200
    job = w.poll()["job"]
    img = w.dev("GET", f"/jobs/{job['id']}/image")
    assert len(img.content) == job["size"] >= 33792
    assert hashlib.sha256(img.content).hexdigest() == job["sha256"]
    assert Image.open(io.BytesIO(img.content)).size == (640, 1024)
    for s in ("sending", "printing"):
        assert w.report(job, s).status_code == 200
    assert w.sent()[0]["state"] == "printing"
    assert w.report(job, "printed").status_code == 200
    assert w.report(job, "printed").status_code == 200  # doppelte Meldung
    assert w.sent()[0]["state"] == "printed"
    assert w.sql("SELECT count(*) FROM images") == [(0,)]
    assert w.dev("GET", f"/jobs/{job['id']}/image").status_code == 410


def test_no_readable_image_on_disk(w):
    w.send()
    job = w.poll()["job"]
    plain = w.dev("GET", f"/jobs/{job['id']}/image").content
    sealed = w.sql("SELECT sealed FROM images")[0][0]
    everything = b"".join(p.read_bytes() for p in w.tmp.iterdir())
    assert plain[:64] not in everything and b"JFIF" not in everything
    assert w.key.encode() not in everything
    with pytest.raises(Exception):
        security.unseal(security.new_device_key(), job["id"], sealed)
    w.report(job, "printed")
    after = b"".join(p.read_bytes() for p in w.tmp.iterdir())
    assert sealed[1000:1064] not in after


def test_crop_rotation_and_landscape():
    im = Image.new("RGB", (1000, 500), "red")
    im.paste("blue", (500, 0, 1000, 500))
    buf = io.BytesIO(); im.save(buf, "PNG")
    px = lambda data, xy: Image.open(io.BytesIO(data)).convert("RGB").getpixel(xy)
    # Nur rechte Hälfte: alles blau
    out = imaging.render(buf.getvalue(), None, "portrait", 0, (.6, 0, .9, 1))
    assert px(out, (20, 20))[2] > 200 and px(out, (620, 1000))[2] > 200
    # Im Uhrzeigersinn gedreht: links (rot) ist oben
    out = imaging.render(buf.getvalue(), None, "portrait", 1, (0, 0, 1, 1))
    assert px(out, (320, 50))[0] > 200 and px(out, (320, 970))[2] > 200
    # Querformat wird wie im Referenzskript gegen den Uhrzeigersinn gedreht: rechts (blau) ist oben
    out = imaging.render(buf.getvalue(), None, "landscape", 0, (0, 0, 1, 1))
    assert px(out, (320, 50))[2] > 200 and px(out, (320, 970))[0] > 200


def test_overlay_and_size_limit():
    import os
    ov = Image.new("RGBA", (640, 1024), (0, 0, 0, 0)); ov.paste((255, 255, 255, 255), (0, 0, 640, 100))
    b = io.BytesIO(); ov.save(b, "PNG")
    out = Image.open(io.BytesIO(imaging.render(jpeg(), b.getvalue(), "portrait", 0, (0, 0, 1, 1))))
    assert min(out.getpixel((300, 40))) > 240 and out.getpixel((300, 500))[1] < 80
    noise = io.BytesIO(); Image.frombytes("RGB", (640, 1024), os.urandom(640 * 1024 * 3)).save(noise, "PNG")
    assert len(imaging.render(noise.getvalue(), None, "portrait", 0, (0, 0, 1, 1))) <= imaging.MAX_LEN
    with pytest.raises(imaging.BadImage):
        imaging.render(b"kein bild", None, "portrait", 0, (0, 0, 1, 1))


def test_color_cube(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    rows = [f"{b} {g} {r}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]  # tauscht Rot und Blau
    (tmp_path / "color.cube").write_text("LUT_3D_SIZE 2\n" + "\n".join(rows))
    px = Image.open(io.BytesIO(imaging.render(jpeg(color=(250, 0, 0)), None, "portrait", 0, (0, 0, 1, 1)))).getpixel((9, 9))
    assert px[2] > 230 and px[0] < 20


def test_stuck_photo_retries_by_itself(w):
    w.send(); w.send(ref="ref-00002")
    first = w.poll()["job"]
    w.report(first, "printed")
    job = w.poll()["job"]  # ohne Bestätigung geht es gleich weiter
    for _ in range(config.MAX_ATTEMPTS + 1):
        w.report(job, "printing")
        assert w.report(job, "failed", problem="photo_stuck").status_code == 200
        p = w.poll()
        assert p["job"] is None and p["hold"] is True
        assert w.users["Jana"].get("/api/overview").json()["printer"]["problem"] == "photo_stuck"
        assert w.sent()[0]["state"] == "queued" and "stuck" not in w.users["Tom"].get("/api/overview").text
        assert 170 <= w.sql("SELECT retry_at FROM devices")[0][0] - w.sql("SELECT last_seen FROM devices")[0][0] <= 180
        w.sql("UPDATE devices SET retry_at=retry_at-1000")
        again = w.poll()["job"]
        assert again["id"] == job["id"]
    w.report(again, "printed")
    assert w.users["Jana"].get("/api/overview").json()["printer"]["problem"] is None
    assert w.sql("SELECT count(*) FROM images") == [(0,)]


def test_waits_while_printer_not_ready_and_hides_problem_from_sender(w):
    w.send()
    assert w.poll("not_ready", problem="paper_empty")["job"] is None
    assert "paper" not in w.users["Tom"].get("/api/overview").text
    assert w.users["Jana"].get("/api/overview").json()["printer"]["problem"] == "paper_empty"
    assert w.poll()["job"]


def test_retry_then_failed_then_manual(w):
    w.send()
    for _ in range(config.MAX_ATTEMPTS):
        w.sql("UPDATE jobs SET not_before=0")
        job = w.poll()["job"]
        w.report(job, "failed", problem="battery_low")
        assert w.poll()["job"] is None  # Pause vor dem nächsten Versuch
    w.sql("UPDATE jobs SET not_before=0")
    assert w.poll()["job"] is None
    assert w.sent()[0]["state"] == "queued"
    jana = w.users["Jana"]
    assert jana.get("/api/overview").json()["incoming"][0]["state"] == "failed"
    assert w.users["Tom"].post(f"/api/jobs/{job['id']}/retry").status_code == 404
    jana.post(f"/api/jobs/{job['id']}/retry")
    assert w.poll()["job"]["id"] == job["id"]


def test_restart_while_sending_repeats_but_while_printing_asks(w):
    w.send()
    job = w.poll()["job"]
    assert w.poll()["job"]["id"] == job["id"]
    w.report(job, "printing")
    assert w.poll()["job"] is None
    assert w.sent()[0]["state"] == "unclear"
    assert w.users["Jana"].post(f"/api/jobs/{job['id']}/confirm").status_code == 200
    assert w.sql("SELECT count(*) FROM images") == [(0,)]


def test_lease_expiry(w):
    from app import main
    w.send(); job = w.poll()["job"]; w.report(job, "printing")
    w.sql("UPDATE jobs SET updated=updated-1000")
    main.run_cleanup()
    assert w.sent()[0]["state"] == "unclear"
    assert w.report(job, "printed").status_code == 200  # späte Meldung zählt noch
    assert w.sent()[0]["state"] == "printed"


def test_clear_cancel_and_new_key(w):
    w.send(); w.send(ref="ref-00002"); w.send(ref="ref-00003")
    job = w.poll()["job"]
    tom = w.users["Tom"]
    assert tom.post(f"/api/jobs/{job['id']}/cancel").status_code == 409
    other = next(j for j in w.sent() if j["id"] != job["id"])
    assert tom.post(f"/api/jobs/{other['id']}/cancel").status_code == 200
    assert w.users["Jana"].post("/api/printer/clear").json() == {"removed": 2}
    assert w.report(job, "printing").status_code == 410
    w.send(ref="ref-00004")
    old = w.key
    w.key = w.admin.post(f"/api/admin/users/{w.ids['Jana']}/device").json()["key"]
    assert w.sql("SELECT count(*) FROM images") == [(0,)]
    assert w.dev("POST", "/poll", key=old, json={"state": "ready"}).status_code == 401
    assert w.dev("POST", "/poll", key=w.key.lower().replace("-", ""), json={"state": "ready"}).status_code == 200


def test_send_is_idempotent_and_needs_printer(w):
    w.send(); w.send()
    assert len(w.sent()) == 1
    r = w.send(who="Jana", to=("Tom",))
    assert r.status_code == 409 and "Tom" in r.json()["detail"]


def test_access_control(w):
    from fastapi.testclient import TestClient
    from app import main
    tom = w.users["Tom"]
    for m, p in (("GET", "/api/admin/users"), ("POST", "/api/admin/users"), ("POST", f"/api/admin/users/{w.ids['Tom']}/device"),
                 ("DELETE", f"/api/admin/users/{w.ids['Jana']}"), ("POST", f"/api/admin/users/{w.ids['Jana']}/clear")):
        assert tom.request(m, p, json={"name": "x"}).status_code == 403, p
    anon = w.client()
    for p in ("/api/me", "/api/overview", "/api/admin/users"):
        assert anon.get(p).status_code == 401
    assert TestClient(main.app).post("/api/login", json={"name": "Tom", "password": "geheim-123"}).status_code == 403
    assert anon.post("/api/login", json={"name": "tom", "password": "geheim-123"}).status_code == 200
    w.send(); job = w.sent()[0]
    w.admin.post("/api/admin/users", json={"name": "Mia", "password": "geheim-123"})
    mia = w.client(); mia.post("/api/login", json={"name": "Mia", "password": "geheim-123"})
    assert mia.post(f"/api/jobs/{job['id']}/cancel").status_code == 404
    for _ in range(10):
        anon.post("/api/login", json={"name": "Tom", "password": "falsch"})
    assert anon.post("/api/login", json={"name": "Tom", "password": "geheim-123"}).status_code == 429


def test_invite_once_and_reset_logs_out(w):
    link = w.admin.post(f"/api/admin/users/{w.ids['Tom']}/invite").json()["invite"]
    c = w.client(); body = {"token": w.token(link), "name": "Tom", "password": "neues-passwort"}
    assert c.post("/api/invite/accept", json=body).status_code == 200
    assert c.post("/api/invite/accept", json=body).status_code == 404
    assert w.users["Tom"].get("/api/me").status_code == 401


def test_delete_user_removes_jobs(w):
    w.send()
    assert w.admin.delete(f"/api/admin/users/{w.ids['Jana']}").status_code == 200
    assert w.sql("SELECT count(*) FROM images") == [(0,)]
    assert w.sent() == []


def test_body_limit(w):
    r = w.users["Tom"].post("/api/jobs", content=b"x" * (config.MAX_BODY + 1))
    assert r.status_code == 413


def test_range_download(w):
    w.send(); job = w.poll()["job"]
    path = f"/jobs/{job['id']}/image"
    get = lambda r: w.admin.get("/api/device/v1" + path, headers={"Authorization": "Bearer " + w.key, "Range": r})
    whole = w.dev("GET", path).content
    parts, pos = b"", 0
    while pos < job["size"]:
        r = get(f"bytes={pos}-{pos + 4095}")
        assert r.status_code == 206 and r.headers["content-range"].endswith(f"/{job['size']}")
        parts += r.content; pos += len(r.content)
    assert parts == whole
    assert get(f"bytes={job['size']}-").status_code == 416 and get("bytes=abc").status_code == 416


def test_missing_cartridge_keeps_image_and_warns_owner_only(w):
    w.send()
    jana, tom = w.users["Jana"], w.users["Tom"]
    for _ in range(config.MAX_ATTEMPTS + 1):  # zählt nicht als Versuch
        job = w.poll()["job"]
        w.report(job, "printing")
        assert w.report(job, "failed", problem="cartridge_missing").status_code == 200
        p = w.poll()  # Gerät meldet sich bereit, weil der Drucker im Ruhezustand nichts merkt
        assert p["job"] is None and p["hold"] is True
        printer = jana.get("/api/overview").json()["printer"]
        assert printer["blocked"] and printer["problem"] == "cartridge_missing"
        assert w.sent()[0]["state"] == "queued" and "cartridge" not in tom.get("/api/overview").text
        assert w.sql("SELECT count(*) FROM images") == [(1,)]
        jana.post("/api/printer/resolved", json={"new_cartridge": True})
    again = w.poll()["job"]
    assert again["id"] == job["id"]
    w.report(again, "printed")
    assert w.sql("SELECT count(*) FROM images") == [(0,)]


def test_counters_and_battery(w):
    get = lambda: w.users["Jana"].get("/api/overview").json()["printer"]
    w.poll(printer={"battery": 80, "jobs_done": 65530, "jobs_failed": 4, "status_raw": "00" * 17})
    assert get()["sheets"] is None
    w.users["Jana"].post("/api/printer/resolved", json={"new_cartridge": True})
    assert get()["sheets"] == 0
    w.poll(printer={"jobs_done": 2})  # 16-Bit-Zähler läuft über
    assert get()["sheets"] == 8 and get()["info"]["printer"]["battery"] == 80


def test_old_database_gets_new_columns(tmp_path, monkeypatch):
    import sqlite3
    from app import db
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    con = sqlite3.connect(tmp_path / "printchat.db")
    con.executescript(db.SCHEMA.replace(",\n  blocked TEXT,\n  retry_at INTEGER,\n  cartridge_start INTEGER", "")); con.close()
    db.init(); db.init()
    with db.read() as con:
        con.execute("SELECT blocked, retry_at, cartridge_start FROM devices")
