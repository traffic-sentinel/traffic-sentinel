"""Password hashing with the standard library's scrypt."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading

# 32 MB for each check, three passes: slow to guess, fast enough to sign in.
N, R, P = 2**15, 8, 3
# A few at a time, so a burst of sign-ins cannot use up the server's memory.
_slots = threading.BoundedSemaphore(3)


def _scrypt(password: str, salt: bytes) -> str:
    with _slots:
        return hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=2**26, dklen=32).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt)}"


# Checked when there is no such person, so the answer takes as long either way.
_NOBODY = f"{'00' * 16}${'00' * 32}"


def password_matches(password: str, stored: str | None) -> bool:
    salt, expected = (stored or _NOBODY).split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), expected) and stored is not None
