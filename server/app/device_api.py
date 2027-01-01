"""Schnittstelle für den ESP32. Beschreibung: docs/GERAETE-API.md"""
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from . import config, db, firmware, queue, security

router = APIRouter(prefix="/api/device/v1")

Problem = Literal["cartridge_missing", "paper_empty", "cartridge_empty", "battery_low", "too_hot", "photo_stuck",
                  "printer_unreachable", "printer_error"]


class Printer(BaseModel):
    name: str | None = Field(None, max_length=40)
    temperature: int | None = Field(None, ge=0, le=65535)
    battery: int | None = Field(None, ge=0, le=100)
    jobs_done: int | None = Field(None, ge=0, le=65535)
    jobs_failed: int | None = Field(None, ge=0, le=65535)
    status_raw: str | None = Field(None, pattern=r"^([0-9a-fA-F]{2}){1,64}$")


class UpdateFailed(BaseModel):
    build: int
    reason: str = Field(max_length=40, pattern=r"^[a-z0-9_]+$")


class Poll(BaseModel):
    state: Literal["ready", "busy", "not_ready"]
    problem: Problem | None = None
    firmware: str | None = Field(None, max_length=40)
    firmware_build: int | None = Field(None, ge=0, lt=2 ** 31)
    update_failed: UpdateFailed | None = None
    rssi: int | None = Field(None, ge=-200, le=50)
    printer: Printer | None = None


class JobStatus(BaseModel):
    state: Literal["sending", "printing", "printed", "failed", "unclear"]
    problem: Problem | None = None
    printer: Printer | None = None


def device_key(authorization: str = Header("")) -> str:
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not key or len(key) > 100:
        raise HTTPException(401, "Geräteschlüssel fehlt.")
    return key


def find_device(con, key):
    dev = con.execute("SELECT * FROM devices WHERE key_hash=?", (security.device_key_hash(key),)).fetchone()
    if not dev:
        raise HTTPException(401, "Geräteschlüssel unbekannt.")
    return dev


def seen(con, dev, state, problem, **info):
    old = json.loads(dev["info"])
    merged = old | {k: v for k, v in info.items() if v is not None}
    merged["printer"] = (old.get("printer") or {}) | (info.get("printer") or {})
    con.execute("UPDATE devices SET last_seen=?, state=?, problem=?, info=? WHERE user_id=?",
                (queue.now(), state, problem, json.dumps(merged), dev["user_id"]))


def find_job(con, dev, job_id):
    job = con.execute("SELECT * FROM jobs WHERE id=? AND recipient_id=?", (job_id, dev["user_id"])).fetchone()
    if not job or job["state"] == "cancelled":
        raise HTTPException(410, "Auftrag gibt es nicht mehr.")
    return job


@router.post("/poll")
def poll(body: Poll, key: str = Depends(device_key)):
    with db.tx() as con:
        dev = find_device(con, key)
        seen(con, dev, body.state, body.problem, firmware=body.firmware, build=body.firmware_build, rssi=body.rssi,
             printer=body.printer and body.printer.model_dump(exclude_none=True))
        queue.expire_leases(con)
        if body.state == "ready":
            queue.recover(con, dev)
        # Ein Update geht vor: Druckt ein Gerät wegen eines Fehlers nicht, käme die Korrektur sonst nie an.
        update = body.state != "busy" and firmware.offer(con, dev, body.firmware_build,
                                                         body.update_failed and body.update_failed.model_dump()) or None
        job = queue.claim(con, dev) if body.state == "ready" and not update else None
        return {
            "job": job and {"id": job["id"], "size": job["size"], "sha256": job["sha256"], "copies": 1},
            "hold": queue.paused(dev),
            "update": update,
            "poll_after": config.POLL_SECONDS,
            "settings": config.DEVICE_SETTINGS,
        }


@router.get("/jobs/{job_id}/image")
def image(job_id: str, key: str = Depends(device_key), range_: str = Header("", alias="Range")):
    """Ganzes Bild oder mit `Range: bytes=a-b` ein Stück davon, für ESP32 ohne PSRAM."""
    with db.read() as con:
        job = find_job(con, find_device(con, key), job_id)
        row = con.execute("SELECT sealed FROM images WHERE job_id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(410, "Bild ist schon gelöscht.")
    if job["state"] != "sending":
        raise HTTPException(409, "Auftrag ist diesem Gerät gerade nicht zugeteilt.")
    data = security.unseal(key, job_id, row["sealed"])
    return ranged(range_, len(data), job["sha256"], "image/jpeg", lambda start, n: data[start:start + n])


@router.get("/firmware/{build}")
def firmware_file(build: int, key: str = Depends(device_key), range_: str = Header("", alias="Range")):
    with db.read() as con:
        dev = find_device(con, key)
        row = con.execute("SELECT size, sha256 FROM firmware WHERE build=?", (build,)).fetchone()
        if not row or dev["update_build"] != build:
            raise HTTPException(410, "Dieses Update ist für das Gerät nicht freigegeben.")
        return ranged(range_, row["size"], row["sha256"], "application/octet-stream", lambda start, n: con.execute(
            "SELECT substr(data, ?, ?) FROM firmware WHERE build=?", (start + 1, n, build)).fetchone()[0])


def ranged(range_, size, sha256, media_type, read):
    headers = {"X-SHA256": sha256, "Accept-Ranges": "bytes"}
    if not range_:
        return Response(read(0, size), media_type=media_type, headers=headers)
    m = re.fullmatch(r"bytes=(\d{1,9})-(\d{0,9})", range_.strip())
    start = int(m[1]) if m else size
    end = min(int(m[2]), size - 1) if m and m[2] else size - 1
    if start > end:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(read(start, end + 1 - start), status_code=206, media_type=media_type, headers=headers)


@router.post("/jobs/{job_id}/status")
def job_status(job_id: str, body: JobStatus, key: str = Depends(device_key)):
    with db.tx() as con:
        dev = find_device(con, key)
        job = find_job(con, dev, job_id)
        busy = body.state in queue.ACTIVE
        seen(con, dev, "busy" if busy else "not_ready" if body.problem else "ready", body.problem,
             printer=body.printer and body.printer.model_dump(exclude_none=True))
        if job["state"] == "printed":
            pass  # Meldung kam doppelt an
        elif body.state == "printed":
            queue.mark_printed(con, job)
        elif job["state"] not in queue.ACTIVE:
            raise HTTPException(409, "Auftrag ist diesem Gerät gerade nicht zugeteilt.")
        elif body.state == "failed":
            queue.report_failed(con, job, body.problem)
        elif body.state == "sending" and job["state"] == "printing":
            raise HTTPException(409, "Auftrag wird schon gedruckt.")
        elif body.state == "unclear":
            queue.mark_unclear(con, job)
        else:
            queue.set_state(con, job_id, body.state)
    return {"ok": True}
