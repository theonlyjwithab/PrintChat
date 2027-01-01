"""Benachrichtigungen aufs Handy per Web Push.

Nachrichten landen in derselben Transaktion wie das Ereignis in `outbox`, ein Hintergrund-Thread
verschickt sie. Sie enthalten nur kurzen Text, nie ein Bild, und gehen Ende-zu-Ende-verschlüsselt
über den Push-Dienst des Browsers (Google, Apple, Mozilla oder Microsoft).
"""
import base64
import json
import logging
import os
import threading
import time
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from . import config, db

log = logging.getLogger("uvicorn.error")
# Der Server schickt nur an bekannte Push-Dienste, nicht an beliebige Adressen.
HOSTS = ("fcm.googleapis.com", ".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
RETRIES = (60, 300, 900, 3600)
TTL = 86400

TEXTS = {  # Code: (Titel, Text, Seite, Einstellung)
    "printed": ("Gedruckt", "Dein Foto für {name} ist gedruckt.", "status", "notify_printed"),
    "received": ("Ein Foto für dich", "Es kommt von {name} und liegt in deinem Drucker.", "drucker", "notify_received"),
    "photo_stuck": ("Bitte Foto entnehmen", "Im Drucker steckt noch ein Foto. Das nächste wartet schon.", "drucker", "notify_printer"),
    "cartridge": ("Kartusche leer oder nicht eingelegt", "Ein Foto wartet auf den Druck. Leg eine Kartusche ein und bestätige sie in der App.", "drucker", "notify_printer"),
    "failed": ("Ein Foto lässt sich nicht drucken", "Schau bitte nach deinem Drucker. Das Foto ist noch da.", "drucker", "notify_printer"),
    "unclear": ("Wurde das Foto gedruckt?", "Die Verbindung zum Drucker ist abgerissen. Sag in der App kurz, ob das Foto da ist.", "drucker", "notify_printer"),
    "welcome": ("Benachrichtigungen sind an", "So meldet sich PrintChat ab jetzt bei dir.", "status", None),
}


def allowed(endpoint: str) -> bool:
    try:
        url = urlsplit(endpoint)
        return url.scheme == "https" and url.port in (None, 443) and url.username is None and any(
            url.hostname == h or h[0] == "." and url.hostname.endswith(h) for h in HOSTS)
    except (ValueError, AttributeError):
        return False


_key = None
_key_lock = threading.Lock()


def key() -> Vapid:
    """Schlüsselpaar, mit dem sich dieser Server bei den Push-Diensten ausweist."""
    global _key
    path = config.DATA_DIR / "vapid.pem"
    with _key_lock:
        if _key is None or _key[0] != path:
            if not path.exists():
                pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                tmp = path.with_suffix(".tmp")
                with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                    f.write(pem)
                tmp.replace(path)
            _key = (path, Vapid.from_pem(path.read_bytes()))
    return _key[1]


def public_key() -> str:
    raw = key().public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


_auth: dict = {}


def auth_headers(endpoint: str) -> dict:
    """Apple möchte höchstens einmal pro Stunde ein neues Token, daher wird es wiederverwendet."""
    url = urlsplit(endpoint)
    aud, t = f"{url.scheme}://{url.netloc}", time.time()
    contact = f"https://{urlsplit(config.PUBLIC_URL).hostname}"  # Pflichtangabe, ohne Port
    slot = (str(config.DATA_DIR), aud)
    if slot not in _auth or _auth[slot][0] < t:
        _auth[slot] = (t + 6 * 3600, key().sign({"aud": aud, "sub": contact, "exp": int(t) + 12 * 3600}))
    return dict(_auth[slot][1])


def notify(con, user_id, code, name="", session=None):
    title, body, page, pref = TEXTS[code]
    if pref and not con.execute(f"SELECT {pref} FROM users WHERE id=?", (user_id,)).fetchone()[0]:
        return
    payload = json.dumps({"title": title, "body": body.format(name=name), "page": page,
                          "tag": "drucker" if page == "drucker" else None}, ensure_ascii=False)
    con.execute("INSERT INTO outbox (endpoint, payload, created) SELECT endpoint, ?, ? FROM push_subs "
                "WHERE user_id=? AND (? IS NULL OR session_hash=?)", (payload, int(time.time()), user_id, session, session))


def send(sub, payload: str) -> int:
    """HTTP-Status des Push-Dienstes, 0 ohne Verbindung."""
    info = {"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}
    with requests.Session() as http:
        http.max_redirects = 0
        try:
            return webpush(info, payload.encode(), headers={**auth_headers(sub["endpoint"]), "Urgency": "high"},
                           ttl=TTL, timeout=10, requests_session=http).status_code
        except WebPushException as e:
            return e.response.status_code if e.response is not None else 400
        except requests.RequestException:
            return 0


def deliver():
    t = int(time.time())
    with db.read() as con:
        rows = con.execute("SELECT o.id, o.payload, o.tries, o.created, s.* FROM outbox o JOIN push_subs s ON s.endpoint=o.endpoint "
                           "WHERE o.next_try<=? ORDER BY o.id LIMIT 50", (t,)).fetchall()
    for row in rows:
        try:
            status = send(row, row["payload"])
        except Exception:  # z. B. kaputter Schlüssel im Abo
            log.exception("Benachrichtigung ließ sich nicht verschicken")
            status = 400
        with db.tx() as con:
            if status in (404, 410):  # App gelöscht oder Erlaubnis entzogen
                con.execute("DELETE FROM push_subs WHERE endpoint=?", (row["endpoint"],))
            elif (status == 0 or status == 429 or status >= 500) and row["tries"] < len(RETRIES):
                con.execute("UPDATE outbox SET tries=tries+1, next_try=? WHERE id=?", (t + RETRIES[row["tries"]], row["id"]))
            else:
                if status >= 300 or status == 0:
                    log.warning("Push-Dienst %s lehnt ab: %s", urlsplit(row["endpoint"]).hostname, status)
                con.execute("DELETE FROM outbox WHERE id=?", (row["id"],))


def worker(stop: threading.Event):
    while not stop.is_set():
        db.changed.wait(60)
        db.changed.clear()
        try:
            deliver()
        except Exception:
            log.exception("Benachrichtigungen fehlgeschlagen")
            stop.wait(5)
