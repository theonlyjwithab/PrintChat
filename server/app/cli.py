"""Notausgang, falls der Admin sein Passwort vergessen hat:
docker compose exec app python -m app.cli"""
from . import db
from .main import admin_invite

if __name__ == "__main__":
    db.init()
    print("Neues Admin-Passwort setzen (Link gilt 7 Tage):\n\n   ", admin_invite())
