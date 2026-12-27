"""The admin's password and login sessions."""

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

COOKIE = "insiderwatch_session"
SESSION_LENGTH = timedelta(hours=12)
MIN_PASSWORD = 10
MAX_PASSWORD = 200
MAX_TRIES, TRY_SECONDS = 5, 300


def _scrypt(password: str, salt: bytes) -> bytes:
    # Slow on purpose, so a stolen database can't be guessed through quickly
    return hashlib.scrypt(password.encode("utf-8", "replace"), salt=salt, n=2**14, r=8, p=5)


def hash_password(password: str) -> str:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"the password must have {MIN_PASSWORD} to {MAX_PASSWORD} characters")
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt, expected = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(expected))


class LoginLimit:
    """After 5 wrong passwords in 5 minutes from one address, it has to wait."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.tries: dict[str, deque[float]] = defaultdict(deque)

    def take(self, address: str) -> bool:
        """Count a try before checking it, so parallel guesses can't slip through."""
        with self.lock:
            tries, now = self.tries[address], self.clock()
            while tries and now - tries[0] >= TRY_SECONDS:
                tries.popleft()
            if len(tries) >= MAX_TRIES:
                return False
            tries.append(now)
            return True

    def reset(self, address: str) -> None:
        with self.lock:
            self.tries.pop(address, None)
