"""Firmware-Updates für die ESP32. Dateiformat und Ablauf: docs/GERAETE-API.md, Abschnitt Fernupdate.

Signiert wird auf dem Laptop (tools/firmware_paket.py). Der private Schlüssel kommt nie auf den
Server. Verbindlich prüft der ESP32, die Prüfung hier fängt nur Verwechslungen früh ab.
"""
import base64
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

MAGIC = b"PRINTCHAT-FW1\n"
MAX_SIZE = 1_900_544  # ein App-Platz im Flash
MAX_OFFERS = 10  # danach gilt ein Update als gescheitert, auch wenn das Gerät nichts meldet


class BadPackage(ValueError):
    pass


def signed_text(build: int, size: int, sha256: str) -> bytes:
    return f"printchat-fw\n{build}\n{size}\n{sha256}\n".encode()


def unpack(blob: bytes) -> dict:
    try:
        if not blob.startswith(MAGIC):
            raise ValueError
        head, data = blob[len(MAGIC):].split(b"\n", 1)
        meta = json.loads(head)
        build, signature, public = meta["build"], meta["signature"], meta["public_key"]
        if type(build) is not int or not 0 < build < 2 ** 31:
            raise ValueError
        key = serialization.load_der_public_key(base64.b64decode(public, validate=True))
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            raise ValueError
        sig = base64.b64decode(signature, validate=True)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise BadPackage("Das ist kein Firmware-Paket für PrintChat.") from e
    if not 0 < len(data) <= MAX_SIZE or data[0] != 0xE9:
        raise BadPackage("Die Firmware im Paket ist beschädigt oder zu groß.")
    sha = hashlib.sha256(data).hexdigest()
    try:
        key.verify(sig, signed_text(build, len(data), sha), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as e:
        raise BadPackage("Die Signatur passt nicht zur Firmware.") from e
    return {"build": build, "version": str(meta.get("version") or build)[:40], "size": len(data), "sha256": sha,
            "signature": signature, "public_key": public, "data": data}


def offer(con, device, reported: int | None, failed: dict | None):
    """Freigegebenes Update für die Antwort auf /poll, sonst None."""
    target = device["update_build"]
    if target is None or reported is None:
        return None
    set_ = lambda sql, *a: con.execute(f"UPDATE devices SET {sql} WHERE user_id=?", (*a, device["user_id"]))
    if reported >= target:
        set_("update_build=NULL, update_error=NULL, update_offers=0")
        return None
    if device["update_error"]:
        return None
    # Ohne Angebot seit der Freigabe ist die Meldung alt: Der Admin will es noch einmal versuchen.
    if failed and failed["build"] == target and device["update_offers"]:
        set_("update_error=?", failed["reason"])
        return None
    if device["update_offers"] >= MAX_OFFERS:
        set_("update_error='no_answer'")
        return None
    set_("update_offers=update_offers+1")
    return dict(con.execute("SELECT build, size, sha256, signature FROM firmware WHERE build=?", (target,)).fetchone())
