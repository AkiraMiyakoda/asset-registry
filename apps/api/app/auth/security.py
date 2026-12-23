import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from os import environ
from pathlib import Path
from urllib.parse import urlsplit

from email_validator import validate_email
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

HASH = PasswordHash([Argon2Hasher(time_cost=3, memory_cost=65_536, parallelism=1)])


class Busy(Exception):
    pass


class HashSlots:
    def __init__(self) -> None:
        self.admission = threading.BoundedSemaphore(10)
        self.running = threading.BoundedSemaphore(2)
        self.dummy = HASH.hash(secrets.token_urlsafe(32))

    def run[T](self, operation: Callable[..., T], *args) -> T:
        if not self.admission.acquire(blocking=False):
            raise Busy
        try:
            if not self.running.acquire(timeout=1):
                raise Busy
            try:
                return operation(*args)
            finally:
                self.running.release()
        finally:
            self.admission.release()


def normalize_email(value: str) -> str:
    clean = value.strip().lower()
    if len(clean) > 254:
        raise ValueError("Invalid email")
    address = validate_email(clean, allow_smtputf8=False, check_deliverability=False).ascii_email
    if address is None or len(address) > 254:
        raise ValueError("Invalid email")
    return address.lower()


def normalize_name(value: str) -> str:
    clean = value.strip()
    if not 1 <= len(clean) <= 80 or any(unicodedata.category(c) == "Cc" for c in clean):
        raise ValueError("Invalid name")
    return clean


def validate_password(value: str) -> str:
    if not 12 <= len(value) <= 128:
        raise ValueError("Invalid password length")
    return value


def keyed(key: bytes, domain: str, value: bytes) -> bytes:
    return hmac.digest(key, domain.encode() + b"\x00" + value, "sha256")


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("ascii")).digest()


def origin(value: str, *, referer: bool = False) -> tuple[str, str, int]:
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or any(
        c in value for c in ",\\"
    ):
        raise ValueError("Invalid origin")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or not re.fullmatch(r"(?:\[[0-9a-fA-F:.]+\]|[0-9a-zA-Z.-]+)(?::[0-9]+)?", parsed.netloc)
        or (not referer and (parsed.path or "?" in value or "#" in value))
        or (referer and "#" in value)
    ):
        raise ValueError("Invalid origin")
    port = parsed.port
    if port == 0:
        raise ValueError("Invalid port")
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, parsed.hostname, port


@dataclass(frozen=True)
class AuthSettings:
    allowed_origin: tuple[str, str, int]
    secure: bool
    limit_key: bytes
    csrf_key: bytes
    audit_key: bytes

    @property
    def cookie(self) -> str:
        return "__Host-asset_session" if self.secure else "asset_session_local"

    @classmethod
    def from_environment(cls) -> "AuthSettings | None":
        mode = environ.get("AUTH_MODE")
        if mode is None and not any(name.startswith("AUTH_") for name in environ):
            return None
        config = origin(environ.get("AUTH_ORIGIN", ""))
        if mode == "production" and config[0] == "https":
            secure = True
        elif (
            mode == "local"
            and config[0] == "http"
            and config[1] in {"127.0.0.1", "::1", "localhost"}
        ):
            secure = False
        else:
            raise ValueError("Invalid authentication mode or origin")
        keys = []
        for purpose in ("LIMIT", "CSRF", "AUDIT"):
            try:
                value = Path(environ[f"AUTH_{purpose}_KEY_FILE"]).read_bytes()
            except OSError, KeyError:
                raise ValueError("Authentication key unavailable") from None
            if len(value) != 32 or len(set(value)) == 1:
                raise ValueError("Authentication key must have 32 bytes")
            keys.append(value)
        if len(set(keys)) != 3:
            raise ValueError("Authentication keys must be distinct")
        return cls(config, secure, *keys)

    def csrf(self, session_id: bytes) -> str:
        return (
            base64.urlsafe_b64encode(keyed(self.csrf_key, "csrf", session_id)).decode().rstrip("=")
        )


def peer_key(host: str) -> bytes:
    address = ipaddress.ip_address(host)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((address, 64), strict=False)).encode()
    return str(address).encode()
