"""Passwords in .env may be Fernet-encrypted (they start with gAAAAA), as in Oracle Sentinel."""

import logging

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

FERNET_PREFIX = "gAAAAA"


class PasswordError(ValueError):
    """A password in .env could not be decrypted."""


def resolve_password(value: str, secret_key: str, name: str) -> str:
    """Return the plain password. An encrypted value needs SECRET_KEY; the value itself is never logged."""
    if not value.startswith(FERNET_PREFIX):
        return value
    try:
        fernet = Fernet(secret_key.encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise PasswordError(f"{name} is encrypted, but SECRET_KEY is not a valid Fernet key") from exc
    try:
        return fernet.decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise PasswordError(f"{name} could not be decrypted with SECRET_KEY") from exc


def encrypt_password(plain: str, secret_key: str) -> str:
    return Fernet(secret_key.encode("ascii")).encrypt(plain.encode("utf-8")).decode("ascii")
