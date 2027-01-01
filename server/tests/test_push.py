import base64
import json
import os

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app import config, push

b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Phone:
    """Browser mit Push-Abo, der empfangene Nachrichten wirklich entschlüsselt."""

    def __init__(self, n):
        self.endpoint = f"https://fcm.googleapis.com/fcm/send/{n}"
        self.priv, self.auth, self.got, self.status = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), [], 201
        pub = self.priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.sub = {"endpoint": self.endpoint, "keys": {"p256dh": b64(pub), "auth": b64(self.auth)}}


@pytest.fixture
def phones(w, monkeypatch):
    all_ = {}

    class Response:
        reason = text = ""
        headers = {}

        def __init__(self, status):
            self.status_code = status

    def post(self, url, data=None, headers=None, **kw):
        p = all_[url]
        assert {k.lower(): v for k, v in headers.items()}["authorization"].startswith("vapid t=")
        if p.status == 201:
            p.got.append(json.loads(http_ece.decrypt(data, private_key=p.priv, auth_secret=p.auth, version="aes128gcm")))
        return Response(p.status)

    monkeypatch.setattr("requests.sessions.Session.post", post)
    monkeypatch.setattr(push.db.changed, "wait", lambda t: __import__("time").sleep(.05) or False)

    def add(name):
        p = all_[f"https://fcm.googleapis.com/fcm/send/{name}"] = Phone(name)
        assert w.users[name].post("/api/push/subscribe", json=p.sub).status_code == 200
        return p

    return add


def flush(w):
    import time
    for _ in range(100):
        if not w.sql("SELECT 1 FROM outbox WHERE next_try=0"):
            return
        time.sleep(.05)
    raise AssertionError("Versand hängt")


titles = lambda p: [m["title"] for m in p.got]


def test_printed_reaches_sender_and_recipient(w, phones):
    tom, jana = phones("Tom"), phones("Jana")
    w.send(); w.report(w.poll()["job"], "printed"); flush(w)
    assert [m["body"] for m in tom.got] == ["Dein Foto für Jana ist gedruckt."]
    assert titles(jana) == ["Ein Foto für dich"] and "Tom" in jana.got[0]["body"]
    off = {"printed": False, "received": False, "printer": True}
    for n in ("Tom", "Jana"):
        w.users[n].post("/api/push/prefs", json=off)
    w.send(ref="ref-00002"); w.report(w.poll()["job"], "printed"); flush(w)
    assert len(tom.got) == len(jana.got) == 1


def test_printer_problem_reaches_owner_once(w, phones):
    tom, jana = phones("Tom"), phones("Jana")
    w.send()
    for _ in range(3):
        w.report(w.poll()["job"], "failed", problem="photo_stuck")
        w.sql("UPDATE devices SET retry_at=0")
    w.report(w.poll()["job"], "failed", problem="cartridge_missing"); flush(w)
    assert titles(jana) == ["Bitte Foto entnehmen", "Kartusche leer oder nicht eingelegt"]
    assert tom.got == []


def test_logout_and_password_reset_end_push(w, phones):
    tom, jana = phones("Tom"), phones("Jana")
    w.users["Tom"].post("/api/logout")
    link = w.admin.post(f"/api/admin/users/{w.ids['Jana']}/invite").json()["invite"]
    w.client().post("/api/invite/accept", json={"token": w.token(link), "name": "Jana", "password": "neues-passwort"})
    assert w.sql("SELECT count(*) FROM push_subs") == [(0,)]


def test_same_phone_other_account(w, phones):
    tom = phones("Tom")
    w.users["Jana"].post("/api/push/subscribe", json=tom.sub | {"welcome": True}); flush(w)
    assert titles(tom) == ["Benachrichtigungen sind an"]
    assert w.sql("SELECT user_id FROM push_subs") == [(w.ids["Jana"],)]


def test_gone_is_removed_and_outage_is_retried(w, phones):
    tom, jana = phones("Tom"), phones("Jana")
    tom.status, jana.status = 410, 503
    w.send(); w.report(w.poll()["job"], "printed"); flush(w)
    assert w.sql("SELECT endpoint FROM push_subs") == [(jana.endpoint,)]
    assert w.sql("SELECT tries FROM outbox") == [(1,)]
    jana.status = 201
    w.sql("UPDATE outbox SET next_try=0"); flush(w)
    assert len(jana.got) == 1 and w.sql("SELECT count(*) FROM outbox") == [(0,)]


@pytest.mark.parametrize("url,ok", [
    ("https://web.push.apple.com/abc", True), ("https://updates.push.services.mozilla.com/x", True),
    ("http://fcm.googleapis.com/x", False), ("https://192.168.1.1/x", False), ("https://evil.com/.push.apple.com", False),
    ("https://fcm.googleapis.com.evil.com/x", False), ("https://fcm.googleapis.com:8443/x", False), ("https://a@fcm.googleapis.com/x", False)])
def test_only_known_push_services(url, ok):
    assert push.allowed(url) is ok


def test_server_address_with_port(w, phones, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "https://fotos.example.org:8444")
    push._auth.clear()
    w.users["Tom"].post("/api/push/subscribe", json=(tom := phones("Tom")).sub | {"welcome": True}); flush(w)
    assert len(tom.got) == 1


def test_key_file_is_private(w):
    w.users["Tom"].get("/api/push")
    assert (w.tmp / "vapid.pem").stat().st_mode & 0o777 == 0o600
