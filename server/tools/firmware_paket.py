#!/usr/bin/env python3
"""Signiert ESP32-Firmware für Fernupdates. Läuft auf dem Laptop, nie auf dem Server.

  python tools/firmware_paket.py schluessel
      Legt einmalig das Schlüsselpaar an, mit Passwort. Den privaten Schlüssel an einem zweiten Ort
      sichern: Ohne ihn sind keine Fernupdates mehr möglich.

  python tools/firmware_paket.py paket printchat.bin 0.3.0
      Erzeugt printchat-BUILD.pcfw zum Hochladen in der App unter "Freunde".
      Die Build-Nummer liest das Skript aus der Firmware ("PRINTCHAT-BUILD:12;").

Braucht: pip install cryptography"""
import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

MAX_SIZE = 1_900_544
S = serialization


def password(prompt):
    return (os.environ.get("PRINTCHAT_SCHLUESSEL_PASSWORT") or getpass.getpass(prompt)).encode()


def create(path: Path):
    if path.exists():
        sys.exit(f"{path} gibt es schon. Nicht überschreiben: Die Geräte vertrauen nur diesem Schlüssel.")
    pw = password("Neues Passwort für den Schlüssel: ")
    if len(pw) < 10:
        sys.exit("Bitte mindestens 10 Zeichen.")
    if not os.environ.get("PRINTCHAT_SCHLUESSEL_PASSWORT") and getpass.getpass("Noch einmal: ").encode() != pw:
        sys.exit("Die Passwörter stimmen nicht überein.")
    key = ec.generate_private_key(ec.SECP256R1())
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(key.private_bytes(S.Encoding.PEM, S.PrivateFormat.PKCS8, S.BestAvailableEncryption(pw)))
    print(f"Privater Schlüssel: {path}\nJetzt an einem zweiten Ort sichern, nie ins Repository oder auf den Server legen.\n")
    print("Öffentlicher Schlüssel für die Firmware:\n")
    print(key.public_key().public_bytes(S.Encoding.PEM, S.PublicFormat.SubjectPublicKeyInfo).decode())


def package(path: Path, binary: Path, version: str):
    data = binary.read_bytes()
    if len(data) < 24 or data[0] != 0xE9 or struct.unpack_from("<H", data, 12)[0] != 0:
        sys.exit("Das ist keine App-Firmware für den klassischen ESP32.")
    if len(data) > MAX_SIZE:
        sys.exit(f"Die Firmware ist mit {len(data)} Byte zu groß, erlaubt sind {MAX_SIZE}.")
    builds = set(re.findall(rb"PRINTCHAT-BUILD:(\d{1,9});", data))
    if len(builds) != 1:
        sys.exit('In der Firmware muss genau eine Kennung "PRINTCHAT-BUILD:12;" stehen.')
    build, sha = int(builds.pop()), hashlib.sha256(data).hexdigest()
    try:
        key = S.load_pem_private_key(path.read_bytes(), password("Passwort des Schlüssels: "))
    except FileNotFoundError:
        sys.exit(f"{path} fehlt. Zuerst: firmware_paket.py schluessel")
    except ValueError:
        sys.exit("Passwort falsch oder Schlüsseldatei beschädigt.")
    b64 = lambda b: base64.b64encode(b).decode()
    head = {"build": build, "version": version,
            "signature": b64(key.sign(f"printchat-fw\n{build}\n{len(data)}\n{sha}\n".encode(), ec.ECDSA(hashes.SHA256()))),
            "public_key": b64(key.public_key().public_bytes(S.Encoding.DER, S.PublicFormat.SubjectPublicKeyInfo))}
    out = binary.with_name(f"printchat-{build}.pcfw")
    out.write_bytes(b"PRINTCHAT-FW1\n" + json.dumps(head).encode() + b"\n" + data)
    print(f"{out} ist fertig (Version {version}, Build {build}).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--schluessel", type=Path, default=Path.home() / ".printchat" / "firmware-schluessel.pem")
    cmd = ap.add_subparsers(dest="cmd", required=True)
    cmd.add_parser("schluessel")
    p = cmd.add_parser("paket")
    p.add_argument("binary", type=Path)
    p.add_argument("version")
    a = ap.parse_args()
    create(a.schluessel) if a.cmd == "schluessel" else package(a.schluessel, a.binary, a.version)
