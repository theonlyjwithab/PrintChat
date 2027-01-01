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

POLL_SECONDS = 10
ONLINE_SECONDS = 90
# So lange darf ein Gerät zu einem laufenden Auftrag schweigen.
LEASE_SECONDS = 300
MAX_ATTEMPTS = 5
RETRY_SECONDS = 60
# Steckt noch ein Foto, bricht der Drucker ohne Blattverlust ab. So lange bis zum nächsten Versuch.
STUCK_RETRY_SECONDS = 180
