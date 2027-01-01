"""Druck-Warteschlange.

  queued ──► sending ──► printing ──► printed (Bild gelöscht)
     ▲          │            │
     └──────────┘            └──► unclear: Gerät verstummt, evtl. gedruckt. Der Besitzer entscheidet.
  Nach MAX_ATTEMPTS Fehlversuchen: failed. cancelled: zurückgezogen (Bild gelöscht).
"""
import time

from . import config, push

FINAL = ("printed", "cancelled")
ACTIVE = ("sending", "printing")
# Hier hilft nur der Besitzer. Im Ruhezustand erkennt der Drucker diese Probleme nicht, deshalb
# merkt sich der Server die Warnung. Ein steckendes Foto probiert er von selbst wieder, bei der
# Kartusche wartet er auf die Bestätigung in der App.
NEEDS_OWNER = ("cartridge_missing", "cartridge_empty", "paper_empty", "photo_stuck")


def now() -> int:
    return int(time.time())


def set_state(con, job_id, state, not_before=0):
    con.execute("UPDATE jobs SET state=?, updated=?, not_before=? WHERE id=?", (state, now(), not_before, job_id))
    if state in FINAL:
        con.execute("DELETE FROM images WHERE job_id=?", (job_id,))


def requeue(con, job, delay=0):
    if job["attempts"] >= config.MAX_ATTEMPTS:
        set_state(con, job["id"], "failed")
        push.notify(con, job["recipient_id"], "failed")
    else:
        set_state(con, job["id"], "queued", now() + delay)


def report_failed(con, job, problem):
    if problem in NEEDS_OWNER:
        # Nur beim ersten Mal melden, nicht bei jedem neuen Versuch.
        if not con.execute("SELECT 1 FROM devices WHERE user_id=? AND blocked=?", (job["recipient_id"], problem)).fetchone():
            push.notify(con, job["recipient_id"], "photo_stuck" if problem == "photo_stuck" else "cartridge")
        con.execute("UPDATE jobs SET attempts=attempts-1 WHERE id=?", (job["id"],))
        con.execute("UPDATE devices SET blocked=?, retry_at=? WHERE user_id=?",
                    (problem, now() + config.STUCK_RETRY_SECONDS if problem == "photo_stuck" else None, job["recipient_id"]))
        set_state(con, job["id"], "queued")
    else:
        requeue(con, job, config.RETRY_SECONDS)


def paused(device) -> bool:
    return bool(device["blocked"]) and (device["retry_at"] is None or device["retry_at"] > now())


def mark_unclear(con, job):
    set_state(con, job["id"], "unclear")
    push.notify(con, job["recipient_id"], "unclear")


def expire_leases(con):
    limit = now() - config.LEASE_SECONDS
    for job in con.execute("SELECT * FROM jobs WHERE state IN ('sending','printing') AND updated<?", (limit,)).fetchall():
        if job["state"] == "sending":
            requeue(con, job)
        else:
            mark_unclear(con, job)


def recover(con, device):
    """Ein bereites Gerät hat keinen laufenden Auftrag. Gibt es doch einen, wurde es neu gestartet."""
    active = con.execute("SELECT * FROM jobs WHERE recipient_id=? AND state IN ('sending','printing')",
                         (device["user_id"],)).fetchall()
    for job in active:
        if job["state"] == "printing":
            mark_unclear(con, job)
        else:
            requeue(con, job)


def claim(con, device):
    """Nächster Auftrag für ein bereites Gerät oder None."""
    if paused(device):
        return None
    job = con.execute("SELECT * FROM jobs WHERE recipient_id=? AND state='queued' AND not_before<=? "
                      "ORDER BY created, rowid LIMIT 1", (device["user_id"], now())).fetchone()
    if job:
        con.execute("UPDATE jobs SET state='sending', attempts=attempts+1, updated=? WHERE id=?", (now(), job["id"]))
    return job


def mark_printed(con, job, confirmed=False):
    """`confirmed`: Der Empfänger hat es selbst in der App bestätigt und braucht keine Nachricht."""
    name = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM users")}
    own = job["sender_id"] == job["recipient_id"]
    push.notify(con, job["sender_id"], "printed", "dich" if own else name[job["recipient_id"]])
    if not own and not confirmed:
        push.notify(con, job["recipient_id"], "received", name[job["sender_id"]])
    set_state(con, job["id"], "printed")
    con.execute("UPDATE devices SET blocked=NULL, retry_at=NULL, problem=NULL WHERE user_id=?", (job["recipient_id"],))


def clear(con, user_id) -> int:
    rows = con.execute("SELECT id FROM jobs WHERE recipient_id=? AND state NOT IN ('printed','cancelled')", (user_id,)).fetchall()
    for r in rows:
        set_state(con, r["id"], "cancelled")
    return len(rows)


def cleanup(con):
    expire_leases(con)
    t = now()
    con.execute("DELETE FROM sessions WHERE expires<?", (t,))
    con.execute("DELETE FROM jobs WHERE state IN ('printed','cancelled') AND updated<?", (t - config.HISTORY_DAYS * 86400,))
