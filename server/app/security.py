"""Passwörter, Zufallstoken, Geräteschlüssel und Bildverschlüsselung.

Jeder ESP32 hat einen Geräteschlüssel. Der Server speichert davon nur einen Hash und
einen daraus abgeleiteten öffentlichen Schlüssel. Bilder werden mit dem öffentlichen
Schlüssel verschlossen und lassen sich erst wieder öffnen, wenn das Gerät sich mit
seinem Schlüssel meldet. Wer nur die Datenbank stiehlt, sieht keine Bilder.
"""
import hashlib
import secrets
import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
_hash_slots = threading.Semaphore(2)  # schont den RAM des Raspberry Pi
_DUMMY = _hasher.hash("unbenutzt")

KEY_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # ohne I, L, O, U


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def check_password(stored: str | None, password: str) -> bool:
    with _hash_slots:
        try:
            return _hasher.verify(stored or _DUMMY, password) and stored is not None
        except (VerificationError, InvalidHashError):
            return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_device_key() -> str:
    """25 Zeichen, 125 Bit. Abtippbar, etwa `7K2QX-…`."""
    chars = "".join(secrets.choice(KEY_ALPHABET) for _ in range(25))
    return "-".join(chars[i:i + 5] for i in range(0, 25, 5))


def normalize_key(key: str) -> str:
    key = "".join(c for c in key.upper() if c not in "- \t")
    return key.translate(str.maketrans("OIL", "011"))


def device_key_hash(key: str) -> str:
    return hashlib.sha256(b"printchat-auth:" + normalize_key(key).encode()).hexdigest()


def _private_key(key: str) -> X25519PrivateKey:
    seed = HKDF(hashes.SHA256(), 32, None, b"printchat-image-key").derive(normalize_key(key).encode())
    return X25519PrivateKey.from_private_bytes(seed)


def device_public_key(key: str) -> bytes:
    return _private_key(key).public_key().public_bytes_raw()


def _cipher(shared: bytes, ephemeral: bytes, public: bytes) -> ChaCha20Poly1305:
    return ChaCha20Poly1305(HKDF(hashes.SHA256(), 32, ephemeral + public, b"printchat-image").derive(shared))


def seal(public_key: bytes, job_id: str, data: bytes) -> bytes:
    eph = X25519PrivateKey.generate()
    eph_pub = eph.public_key().public_bytes_raw()
    shared = eph.exchange(X25519PublicKey.from_public_bytes(public_key))
    # Der Schlüssel gilt nur für dieses eine Bild, eine feste Nonce ist daher sicher.
    return eph_pub + _cipher(shared, eph_pub, public_key).encrypt(bytes(12), data, job_id.encode())


def unseal(device_key: str, job_id: str, sealed: bytes) -> bytes:
    priv = _private_key(device_key)
    eph_pub, body = sealed[:32], sealed[32:]
    shared = priv.exchange(X25519PublicKey.from_public_bytes(eph_pub))
    return _cipher(shared, eph_pub, priv.public_key().public_bytes_raw()).decrypt(bytes(12), body, job_id.encode())
