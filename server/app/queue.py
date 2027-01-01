"""Druck-Warteschlange.

  queued ──► sending ──► printing ──► printed (Bild gelöscht)
     ▲          │            │
     └──────────┘            └──► unclear: Gerät verstummt, evtl. gedruckt. Der Besitzer entscheidet.
  Nach MAX_ATTEMPTS Fehlversuchen: failed. cancelled: zurückgezogen (Bild gelöscht).
"""
import time

from . import config

FINAL = ("printed", "cancelled")
ACTIVE = ("sending", "printing")
# Hier hilft kein neuer Versuch, sondern nur der Besitzer. Im Ruhezustand erkennt der Drucker
# diese Probleme nicht, deshalb merkt sich der Server sie, bis der Besitzer sie bestätigt.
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
    else:
        set_state(con, job["id"], "queued", now() + delay)


def report_failed(con, job, problem):
    if problem in NEEDS_OWNER:
        con.execute("UPDATE jobs SET attempts=attempts-1 WHERE id=?", (job["id"],))
        con.execute("UPDATE devices SET blocked=? WHERE user_id=?", (problem, job["recipient_id"]))
        set_state(con, job["id"], "queued")
    else:
        requeue(con, job, config.RETRY_SECONDS)


def expire_leases(con):
    limit = now() - config.LEASE_SECONDS
    for job in con.execute("SELECT * FROM jobs WHERE state IN ('sending','printing') AND updated<?", (limit,)).fetchall():
        if job["state"] == "sending":
            requeue(con, job)
        else:
            set_state(con, job["id"], "unclear")


def claim(con, device):
    """Nächster Auftrag für ein bereites Gerät oder None."""
    active = con.execute("SELECT * FROM jobs WHERE recipient_id=? AND state IN ('sending','printing')",
                         (device["user_id"],)).fetchall()
    for job in active:
        # Ein bereites Gerät hat keinen laufenden Auftrag: Es wurde zwischendurch neu gestartet.
        if job["state"] == "printing":
            set_state(con, job["id"], "unclear")
        else:
            requeue(con, job)
    if device["holding"] or device["blocked"]:
        return None
    job = con.execute("SELECT * FROM jobs WHERE recipient_id=? AND state='queued' AND not_before<=? "
                      "ORDER BY created, rowid LIMIT 1", (device["user_id"], now())).fetchone()
    if job:
        con.execute("UPDATE jobs SET state='sending', attempts=attempts+1, updated=? WHERE id=?", (now(), job["id"]))
    return job


def mark_printed(con, job):
    set_state(con, job["id"], "printed")
    con.execute("UPDATE devices SET blocked=NULL WHERE user_id=?", (job["recipient_id"],))
    con.execute("UPDATE devices SET holding=1, problem=NULL WHERE user_id=? AND hold_after_print=1", (job["recipient_id"],))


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
