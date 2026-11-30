"""AES-256-GCM encryption-at-rest and SQLAlchemy TypeDecorators for health data."""

from __future__ import annotations

import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy import Text, TypeDecorator

ENC_PREFIX = "enc:v1:"
_PBKDF2_ITERATIONS = 600_000
_KEY_CACHE: dict[tuple[str, bytes], bytes] = {}


class VaultDecryptionError(RuntimeError):
    """Raised when encrypted health records cannot be decrypted with the configured key."""


def clear_key_cache() -> None:
    """Clear derived AES key cache (used when rotating keys or resetting test fixtures)."""
    _KEY_CACHE.clear()


def is_encrypted_raw(val: object) -> bool:
    """Return True when a raw DB column value carries the AES-256-GCM envelope prefix."""
    return isinstance(val, str) and val.startswith(ENC_PREFIX)


def _get_or_create_salt(salt_path: Path) -> bytes:
    if salt_path.exists():
        raw = salt_path.read_bytes()
        if len(raw) >= 16:
            return raw[:16]
    salt_path.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    salt_path.write_bytes(salt)
    try:
        os.chmod(salt_path, 0o600)
    except OSError:
        pass
    return salt


def _derive_key() -> bytes:
    from .config import get_settings

    settings = get_settings()
    secret = settings.effective_encryption_secret
    if not secret:
        raise VaultDecryptionError("No HEALTH_ENCRYPTION_KEY or APP_PASSPHRASE configured.")
    salt = _get_or_create_salt(settings.vault_salt_path)
    cache_key = (secret, salt)
    cached = _KEY_CACHE.get(cache_key)
    if cached is not None:
        return cached

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    derived = kdf.derive(secret.encode("utf-8"))
    _KEY_CACHE[cache_key] = derived
    return derived


def encrypt_value(plaintext: str) -> str:
    """Encrypt UTF-8 plaintext into `enc:v1:<base64(nonce + ciphertext)>`."""
    nonce = os.urandom(12)
    ciphertext = AESGCM(_derive_key()).encrypt(nonce, plaintext.encode("utf-8"), None)
    token = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_value(raw: str) -> str:
    """Decrypt `enc:v1:` envelope, passing legacy unencrypted strings through cleanly."""
    if not raw.startswith(ENC_PREFIX):
        return raw
    payload_b64 = raw[len(ENC_PREFIX) :]
    try:
        blob = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        if len(blob) < 28:
            raise ValueError("Ciphertext truncated")
        nonce, ct = blob[:12], blob[12:]
        plain = AESGCM(_derive_key()).decrypt(nonce, ct, None)
        return plain.decode("utf-8")
    except Exception as exc:
        raise VaultDecryptionError(
            "Unable to decrypt health vault data. Verify HEALTH_ENCRYPTION_KEY / APP_PASSPHRASE and .vault_salt."
        ) from exc


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_value(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt_value(str(value))


class EncryptedFloat(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_value(repr(float(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return float(value)
        return float(decrypt_value(str(value)))


class EncryptedInt(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_value(str(int(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value)
        return int(float(decrypt_value(str(value))))
