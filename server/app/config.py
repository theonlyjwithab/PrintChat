"""Einstellungen aus Umgebungsvariablen."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data"))
# Adresse, unter der die App erreichbar ist. Steht in Einladungslinks.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:8080").rstrip("/")
SECURE_COOKIES = PUBLIC_URL.startswith("https://")

SESSION_DAYS = 180
INVITE_DAYS = 7
# Nur Metadaten (wer, an wen, wann, Status). Bilder sind da schon gelöscht.
HISTORY_DAYS = 14

MAX_BODY = 16 * 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_WAITING = 50


def _number(name, default, low, high):
    """Zahl aus der Umgebung. Dieselben Grenzen gelten im ESP32 (docs/GERAETE-API.md)."""
    return min(high, max(low, int(os.environ.get(name) or default)))


# Wartezeiten der ESP32. Jedes Gerät übernimmt sie bei der nächsten Abfrage.
POLL_SECONDS = _number("POLL_SECONDS", 10, 5, 300)
DEVICE_SETTINGS = {
    "status_every": _number("STATUS_SECONDS", 10, 5, 60),
    "retry_max": _number("RETRY_MAX_SECONDS", 60, 10, 600),
    "packet_gap_ms": _number("PACKET_GAP_MS", 20, 15, 100),
    "max_temperature": _number("MAX_TEMPERATURE", 55, 40, 55),
    "print_timeout": _number("PRINT_TIMEOUT_SECONDS", 180, 120, 240),
}
ONLINE_SECONDS = max(90, 3 * POLL_SECONDS)

# So lange darf ein Gerät zu einem laufenden Auftrag schweigen.
LEASE_SECONDS = 300
MAX_ATTEMPTS = 5
RETRY_SECONDS = 60
# Steckt noch ein Foto, bricht der Drucker ohne Blattverlust ab. So lange bis zum nächsten Versuch.
STUCK_RETRY_SECONDS = 180
