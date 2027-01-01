import asyncio
import base64
import binascii
import hashlib
import json
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from typing_extensions import Annotated

from . import config, db, device_api, firmware, imaging, push, queue, security

log = logging.getLogger("uvicorn.error")
STATIC = Path(__file__).parent / "static"
COOKIE = "pc_session"


# ---------- Start und Aufräumen ----------

def new_invite(con, user_id) -> str:
    token = security.new_token()
    con.execute("UPDATE users SET invite_hash=?, invite_expires=? WHERE id=?",
                (security.token_hash(token), queue.now() + config.INVITE_DAYS * 86400, user_id))
    return f"{config.PUBLIC_URL}/#einladung={token}"


def admin_invite() -> str:
    """Link, mit dem der Admin sein Passwort setzt. Legt den Admin an, falls es keinen gibt."""
    with db.tx() as con:
        admin = con.execute("SELECT id FROM users WHERE is_admin=1").fetchone()
        uid = admin["id"] if admin else con.execute(
            "INSERT INTO users (name, is_admin, created) VALUES ('Admin', 1, ?)", (queue.now(),)).lastrowid
        return new_invite(con, uid)


async def janitor():
    while True:
        try:
            await asyncio.to_thread(run_cleanup)
        except Exception:
            log.exception("Aufräumen fehlgeschlagen")
        await asyncio.sleep(60)


def run_cleanup():
    with db.tx() as con:
        queue.cleanup(con)


@asynccontextmanager
async def lifespan(app):
    db.init()
    with db.read() as con:
        ready = con.execute("SELECT 1 FROM users WHERE is_admin=1 AND password_hash IS NOT NULL").fetchone()
    if not ready:
        log.warning("Noch kein Admin eingerichtet. Diesen Link öffnen und Passwort setzen:\n\n    %s\n", admin_invite())
    task = asyncio.create_task(janitor())
    stop = threading.Event()
    threading.Thread(target=push.worker, args=(stop,), daemon=True).start()
    yield
    stop.set()
    db.changed.set()
    task.cancel()


app = FastAPI(title="PrintChat", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

CSP = ("default-src 'self'; img-src 'self' blob: data:; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            length = -1
        chunked = "transfer-encoding" in request.headers
        if length < 0 or length > config.MAX_BODY or chunked:
            return JSONResponse({"detail": "Anfrage zu groß."}, 413)
        # Fremde Webseiten können diesen Header nicht setzen (CSRF-Schutz).
        if request.method not in ("GET", "HEAD") and not path.startswith("/api/device/") \
                and request.headers.get("x-printchat") != "1":
            return JSONResponse({"detail": "Anfrage abgelehnt."}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else "no-cache"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    # Ohne Eingabewerte, damit keine Bilddaten oder Passwörter zurückgespiegelt werden.
    fields = [".".join(map(str, e["loc"][1:])) + ": " + e["msg"] for e in exc.errors()]
    return JSONResponse({"detail": "Eingabe ungültig.", "fields": fields}, 422)


app.include_router(device_api.router)


# ---------- Anmeldung ----------

def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with db.read() as con:
            user = con.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                               "WHERE s.token_hash=? AND s.expires>?", (security.token_hash(token), queue.now())).fetchone()
        if user:
            return user
    raise HTTPException(401, "Bitte anmelden.")


def admin_user(user=Depends(current_user)):
    if not user["is_admin"]:
        raise HTTPException(403, "Das darf nur der Admin.")
    return user


def start_session(con, response: Response, user_id):
    token = security.new_token()
    age = config.SESSION_DAYS * 86400
    con.execute("INSERT INTO sessions VALUES (?,?,?)", (security.token_hash(token), user_id, queue.now() + age))
    response.set_cookie(COOKIE, token, max_age=age, httponly=True, samesite="lax", secure=config.SECURE_COOKIES)


failures: dict = defaultdict(deque)


def throttle(key):
    t = time.monotonic()
    if len(failures) > 5000:
        failures.clear()
    q = failures[key]
    while q and q[0] < t - 900:
        q.popleft()
    if len(q) >= 10:
        raise HTTPException(429, "Zu viele Versuche. Bitte in 15 Minuten noch einmal.")
    return q


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=200)]


class Login(BaseModel):
    name: str = Field(max_length=100)
    password: str = Field(max_length=200)


class InviteCheck(BaseModel):
    token: str = Field(max_length=100)


class InviteAccept(InviteCheck):
    name: Name
    password: Password


class PasswordChange(BaseModel):
    old: str = Field(max_length=200)
    new: Password


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    key = (request.client.host if request.client else "", body.name.strip().lower())
    q = throttle(key)
    with db.read() as con:
        user = con.execute("SELECT * FROM users WHERE name=?", (body.name.strip(),)).fetchone()
    if not security.check_password(user and user["password_hash"], body.password):
        q.append(time.monotonic())
        raise HTTPException(401, "Name oder Passwort stimmt nicht.")
    failures.pop(key, None)
    with db.tx() as con:
        start_session(con, response, user["id"])
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with db.tx() as con:
        con.execute("DELETE FROM sessions WHERE token_hash=?", (security.token_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    return {"ok": True}


def invited(con, token):
    user = con.execute("SELECT * FROM users WHERE invite_hash=? AND invite_expires>?",
                       (security.token_hash(token), queue.now())).fetchone()
    if not user:
        raise HTTPException(404, "Dieser Link ist abgelaufen oder wurde schon benutzt. Bitte den Admin um einen neuen.")
    return user


@app.post("/api/invite/check")
def invite_check(body: InviteCheck):
    with db.read() as con:
        user = invited(con, body.token)
    return {"name": user["name"], "new": user["password_hash"] is None}


def taken(con, name, user_id=0):
    if con.execute("SELECT 1 FROM users WHERE name=? AND id<>?", (name, user_id)).fetchone():
        raise HTTPException(409, "Diesen Namen gibt es schon.")


@app.post("/api/invite/accept")
def invite_accept(body: InviteAccept, response: Response):
    hashed = security.hash_password(body.password)
    with db.tx() as con:
        user = invited(con, body.token)
        taken(con, body.name, user["id"])
        con.execute("UPDATE users SET name=?, password_hash=?, invite_hash=NULL, invite_expires=NULL WHERE id=?",
                    (body.name, hashed, user["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        start_session(con, response, user["id"])
    return {"ok": True}


@app.post("/api/password")
def change_password(body: PasswordChange, response: Response, user=Depends(current_user)):
    q = throttle(("password", user["id"]))
    if not security.check_password(user["password_hash"], body.old):
        q.append(time.monotonic())
        raise HTTPException(403, "Das bisherige Passwort stimmt nicht.")
    hashed = security.hash_password(body.new)
    with db.tx() as con:
        con.execute("UPDATE users SET password_hash=? WHERE id=?", (hashed, user["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        start_session(con, response, user["id"])
    return {"ok": True}


# ---------- Senden und Status ----------

class Crop(BaseModel):
    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)


class Send(BaseModel):
    ref: str = Field(min_length=8, max_length=64)
    recipients: list[int] = Field(min_length=1, max_length=20)
    photo: str
    overlay: str | None = None
    orientation: Literal["portrait", "landscape"]
    rotate: int = Field(0, ge=0, le=3)
    crop: Crop


def b64(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Bilddaten sind beschädigt.")


@app.get("/api/me")
def me(user=Depends(current_user)):
    with db.read() as con:
        people = con.execute("SELECT u.id, u.name, d.user_id IS NOT NULL AS printer FROM users u "
                             "LEFT JOIN devices d ON d.user_id=u.id ORDER BY u.name COLLATE NOCASE").fetchall()
    return {"id": user["id"], "name": user["name"], "admin": bool(user["is_admin"]),
            "people": [{"id": p["id"], "name": p["name"], "printer": bool(p["printer"])} for p in people]}


@app.post("/api/jobs")
def send(body: Send, user=Depends(current_user)):
    ids = list(dict.fromkeys(body.recipients))
    try:
        jpeg = imaging.render(b64(body.photo), b64(body.overlay) if body.overlay else None, body.orientation,
                              body.rotate, (body.crop.left, body.crop.top, body.crop.right, body.crop.bottom))
    except imaging.BadImage as e:
        raise HTTPException(422, str(e))
    digest = hashlib.sha256(jpeg).hexdigest()
    with db.tx() as con:
        for rid in ids:
            row = con.execute("SELECT u.name, d.public_key FROM users u LEFT JOIN devices d ON d.user_id=u.id "
                              "WHERE u.id=?", (rid,)).fetchone()
            if not row:
                raise HTTPException(404, "Diese Person gibt es nicht mehr.")
            if not row["public_key"]:
                raise HTTPException(409, f"{row['name']} hat noch keinen Drucker.")
            if con.execute("SELECT 1 FROM jobs WHERE sender_id=? AND recipient_id=? AND client_ref=?",
                           (user["id"], rid, body.ref)).fetchone():
                continue  # Wiederholung nach Verbindungsabbruch, nicht doppelt drucken
            waiting = con.execute("SELECT count(*) FROM images i JOIN jobs j ON j.id=i.job_id WHERE j.recipient_id=?",
                                  (rid,)).fetchone()[0]
            if waiting >= config.MAX_WAITING:
                raise HTTPException(409, f"Die Warteschlange von {row['name']} ist voll.")
            job_id, t = secrets.token_hex(8), queue.now()
            con.execute("INSERT INTO jobs (id, sender_id, recipient_id, client_ref, state, size, sha256, created, updated) "
                        "VALUES (?,?,?,?,'queued',?,?,?,?)", (job_id, user["id"], rid, body.ref, len(jpeg), digest, t, t))
            con.execute("INSERT INTO images VALUES (?,?)", (job_id, security.seal(row["public_key"], job_id, jpeg)))
    return {"ok": True}


# Der Absender erfährt nur, ob gedruckt wurde. Störungen sieht nur der Druckerbesitzer.
SENDER_VIEW = {"failed": "queued", "sending": "printing"}


def sheets(dev):
    """Blätter seit dem Kartuschenwechsel, aus dem 16-Bit-Zähler des Druckers."""
    done = (json.loads(dev["info"]).get("printer") or {}).get("jobs_done")
    return None if done is None or dev["cartridge_start"] is None else (done - dev["cartridge_start"]) % 65536


@app.get("/api/overview")
def overview(user=Depends(current_user)):
    with db.read() as con:
        sent = con.execute("SELECT j.*, u.name FROM jobs j JOIN users u ON u.id=j.recipient_id WHERE sender_id=? "
                           "ORDER BY created DESC, j.rowid DESC LIMIT 50", (user["id"],)).fetchall()
        incoming = con.execute("SELECT j.*, u.name FROM jobs j JOIN users u ON u.id=j.sender_id WHERE recipient_id=? "
                               "AND state NOT IN ('printed','cancelled') ORDER BY created, j.rowid", (user["id"],)).fetchall()
        dev = con.execute("SELECT * FROM devices WHERE user_id=?", (user["id"],)).fetchone()

    def view(j, state):
        return {"id": j["id"], "name": j["name"], "state": state, "created": j["created"], "updated": j["updated"]}

    return {
        "sent": [view(j, SENDER_VIEW.get(j["state"], j["state"])) for j in sent],
        "incoming": [view(j, j["state"]) for j in incoming],
        "printer": dev and {
            "online": bool(dev["last_seen"] and dev["last_seen"] > queue.now() - config.ONLINE_SECONDS
                           or dev["state"] == "busy" and dev["last_seen"] > queue.now() - config.LEASE_SECONDS),
            "last_seen": dev["last_seen"], "state": dev["state"], "problem": dev["blocked"] or dev["problem"],
            "blocked": bool(dev["blocked"]), "sheets": sheets(dev),
            "info": json.loads(dev["info"]),
        },
    }


@app.post("/api/jobs/{job_id}/{action}")
def job_action(job_id: str, action: Literal["cancel", "retry", "confirm"], user=Depends(current_user)):
    with db.tx() as con:
        job = con.execute("SELECT * FROM jobs WHERE id=? AND ? IN (sender_id, recipient_id)", (job_id, user["id"])).fetchone()
        if not job or (action != "cancel" and job["recipient_id"] != user["id"]):
            raise HTTPException(404, "Auftrag nicht gefunden.")
        if action == "cancel":
            if job["state"] not in ("queued", "failed", "unclear"):
                raise HTTPException(409, "Zu spät, das Foto wird schon gedruckt.")
            queue.set_state(con, job_id, "cancelled")
        elif job["state"] not in ("failed", "unclear"):
            raise HTTPException(409, "Das hat sich schon erledigt.")
        elif action == "confirm":
            queue.mark_printed(con, job, confirmed=True)
        else:
            con.execute("UPDATE jobs SET attempts=0 WHERE id=?", (job_id,))
            queue.set_state(con, job_id, "queued")
    return {"ok": True}


class Resolved(BaseModel):
    new_cartridge: bool = False


@app.post("/api/printer/resolved")
def printer_resolved(body: Resolved, user=Depends(current_user)):
    """Der Besitzer hat das Problem behoben oder die Kartusche gewechselt."""
    with db.tx() as con:
        con.execute("UPDATE devices SET blocked=NULL, retry_at=NULL, problem=NULL WHERE user_id=?", (user["id"],))
        if body.new_cartridge:
            con.execute("UPDATE devices SET cartridge_start=json_extract(info, '$.printer.jobs_done') WHERE user_id=?",
                        (user["id"],))
    return {"ok": True}


@app.post("/api/printer/clear")
def printer_clear(user=Depends(current_user)):
    with db.tx() as con:
        return {"removed": queue.clear(con, user["id"])}


# ---------- Benachrichtigungen ----------

class PushKeys(BaseModel):
    p256dh: str = Field(pattern=r"^[A-Za-z0-9_-]{87}=?$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}(==)?$")


class PushSub(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys
    welcome: bool = False


class PushPrefs(BaseModel):
    printed: bool
    received: bool
    printer: bool


@app.get("/api/push")
def push_info(user=Depends(current_user)):
    return {"key": push.public_key(), "printed": bool(user["notify_printed"]), "received": bool(user["notify_received"]),
             "printer": bool(user["notify_printer"])}


@app.post("/api/push/subscribe")
def push_subscribe(body: PushSub, request: Request, user=Depends(current_user)):
    if not push.allowed(body.endpoint):
        raise HTTPException(422, "Dieser Browser nutzt einen unbekannten Push-Dienst.")
    session = security.token_hash(request.cookies[COOKIE])
    with db.tx() as con:
        # Gehört zur Anmeldung: Abmelden oder neues Passwort beendet auch die Benachrichtigungen.
        con.execute("INSERT INTO push_subs VALUES (?,?,?,?,?) ON CONFLICT (endpoint) DO UPDATE SET p256dh=excluded.p256dh, "
                    "auth=excluded.auth, user_id=excluded.user_id, session_hash=excluded.session_hash",
                    (body.endpoint, body.keys.p256dh, body.keys.auth, user["id"], session))
        con.execute("DELETE FROM push_subs WHERE session_hash=? AND endpoint<>?", (session, body.endpoint))
        if body.welcome:
            push.notify(con, user["id"], "welcome", session=session)
    return {"ok": True}


@app.post("/api/push/unsubscribe")
def push_unsubscribe(request: Request, user=Depends(current_user)):
    with db.tx() as con:
        con.execute("DELETE FROM push_subs WHERE session_hash=?", (security.token_hash(request.cookies[COOKIE]),))
    return {"ok": True}


@app.post("/api/push/prefs")
def push_prefs(body: PushPrefs, user=Depends(current_user)):
    with db.tx() as con:
        con.execute("UPDATE users SET notify_printed=?, notify_received=?, notify_printer=? WHERE id=?",
                    (body.printed, body.received, body.printer, user["id"]))
    return {"ok": True}


# ---------- Admin ----------

class NewUser(BaseModel):
    name: Name
    password: Password | None = None


def must_exist(con, user_id):
    user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        raise HTTPException(404, "Diese Person gibt es nicht mehr.")
    return user


@app.get("/api/admin/users")
def admin_users(_=Depends(admin_user)):
    with db.read() as con:
        rows = con.execute(
            "SELECT u.*, d.last_seen, d.info, d.update_build, d.update_error, d.user_id IS NOT NULL AS printer, "
            "(SELECT count(*) FROM images i JOIN jobs j ON j.id=i.job_id WHERE j.recipient_id=u.id) AS waiting "
            "FROM users u LEFT JOIN devices d ON d.user_id=u.id ORDER BY u.name COLLATE NOCASE").fetchall()
    return [{"id": r["id"], "name": r["name"], "admin": bool(r["is_admin"]), "active": r["password_hash"] is not None,
             "printer": bool(r["printer"]), "last_seen": r["last_seen"], "waiting": r["waiting"],
             "firmware": {k: json.loads(r["info"] or "{}").get(k) for k in ("firmware", "build")},
             "update": r["update_build"] and {"build": r["update_build"], "error": r["update_error"]}} for r in rows]


@app.post("/api/admin/users")
def admin_create(body: NewUser, _=Depends(admin_user)):
    hashed = security.hash_password(body.password) if body.password else None
    with db.tx() as con:
        taken(con, body.name)
        uid = con.execute("INSERT INTO users (name, password_hash, created) VALUES (?,?,?)",
                          (body.name, hashed, queue.now())).lastrowid
        return {"id": uid, "invite": None if hashed else new_invite(con, uid)}


@app.post("/api/admin/users/{user_id}/invite")
def admin_reinvite(user_id: int, _=Depends(admin_user)):
    with db.tx() as con:
        must_exist(con, user_id)
        return {"invite": new_invite(con, user_id)}


@app.post("/api/admin/users/{user_id}/device")
def admin_device(user_id: int, _=Depends(admin_user)):
    """Neuer Geräteschlüssel. Ein alter wird ungültig, wartende Bilder werden damit unlesbar und daher gelöscht."""
    key = security.new_device_key()
    with db.tx() as con:
        must_exist(con, user_id)
        queue.clear(con, user_id)
        con.execute("INSERT INTO devices (user_id, key_hash, public_key) VALUES (?,?,?) ON CONFLICT (user_id) DO UPDATE SET "
                    "key_hash=excluded.key_hash, public_key=excluded.public_key, last_seen=NULL, state=NULL, "
                    "problem=NULL, info='{}', blocked=NULL, retry_at=NULL, cartridge_start=NULL, "
                    "update_build=NULL, update_error=NULL, update_offers=0", (user_id, security.device_key_hash(key), security.device_public_key(key)))
    return {"key": key}


@app.post("/api/admin/users/{user_id}/clear")
def admin_clear(user_id: int, _=Depends(admin_user)):
    with db.tx() as con:
        return {"removed": queue.clear(con, user_id)}


@app.delete("/api/admin/users/{user_id}")
def admin_delete(user_id: int, _=Depends(admin_user)):
    with db.tx() as con:
        if must_exist(con, user_id)["is_admin"]:
            raise HTTPException(409, "Der Admin kann nicht gelöscht werden.")
        con.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"ok": True}


# ---------- Firmware der ESP32 ----------

class FirmwareUpload(BaseModel):
    package: str


class Release(BaseModel):
    build: int | None


@app.get("/api/admin/firmware")
def firmware_list(_=Depends(admin_user)):
    with db.read() as con:
        return [dict(r) for r in con.execute("SELECT build, version, size, created FROM firmware ORDER BY build DESC")]


@app.post("/api/admin/firmware")
def firmware_upload(body: FirmwareUpload, _=Depends(admin_user)):
    try:
        fw = firmware.unpack(b64(body.package))
    except firmware.BadPackage as e:
        raise HTTPException(422, str(e))
    with db.tx() as con:
        if con.execute("SELECT 1 FROM firmware WHERE build=?", (fw["build"],)).fetchone():
            raise HTTPException(409, f"Build {fw['build']} gibt es schon. Eine neue Firmware braucht eine höhere Nummer.")
        if con.execute("SELECT 1 FROM firmware WHERE public_key<>?", (fw["public_key"],)).fetchone():
            raise HTTPException(409, "Dieses Paket ist mit einem anderen Schlüssel signiert als die bisherigen. Die Geräte würden es ablehnen.")
        con.execute("INSERT INTO firmware (build, version, size, sha256, signature, public_key, created, data) VALUES (?,?,?,?,?,?,?,?)",
                    (fw["build"], fw["version"], fw["size"], fw["sha256"], fw["signature"], fw["public_key"], queue.now(), fw["data"]))
    return {"build": fw["build"], "version": fw["version"]}


@app.delete("/api/admin/firmware/{build}")
def firmware_delete(build: int, _=Depends(admin_user)):
    with db.tx() as con:
        con.execute("UPDATE devices SET update_build=NULL, update_error=NULL, update_offers=0 WHERE update_build=?", (build,))
        con.execute("DELETE FROM firmware WHERE build=?", (build,))
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/update")
def release_update(user_id: int, body: Release, _=Depends(admin_user)):
    """Gibt einen Build für genau ein Gerät frei, `null` zieht die Freigabe zurück."""
    with db.tx() as con:
        dev = con.execute("SELECT info FROM devices WHERE user_id=?", (user_id,)).fetchone()
        if not dev:
            raise HTTPException(404, "Hier ist kein Drucker verbunden.")
        if body.build is not None:
            if not con.execute("SELECT 1 FROM firmware WHERE build=?", (body.build,)).fetchone():
                raise HTTPException(404, "Diese Firmware gibt es nicht mehr.")
            installed = json.loads(dev["info"]).get("build")
            if installed is None:
                raise HTTPException(409, "Dieses Gerät hat noch keine Firmware gemeldet, die Fernupdates kann.")
            if body.build <= installed:
                raise HTTPException(409, "Auf dem Gerät läuft schon diese oder eine neuere Firmware.")
        con.execute("UPDATE devices SET update_build=?, update_error=NULL, update_offers=0 WHERE user_id=?", (body.build, user_id))
    return {"ok": True}


# ---------- Web-App ----------

@app.get("/api/health")
def health():
    with db.read() as con:
        con.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
