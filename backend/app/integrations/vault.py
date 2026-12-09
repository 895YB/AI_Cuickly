"""Credential vault: envelope encryption for provider credentials.

- Each organization has its own 256-bit data key (DEK), stored only wrapped (AES-256-GCM)
  by the master key (`CREDENTIALS_MASTER_KEY`). The wrap is bound to the organization ID.
- A credential is encrypted with the organization's DEK (AES-256-GCM, random 96-bit nonce).
  The associated data binds the ciphertext to its organization and integration, so a
  ciphertext copied onto another row (or another organization) fails to decrypt.
- Plaintext credentials exist only in memory, only while a connector uses them. The API never
  returns them; it shows the last four characters at most.
"""

from __future__ import annotations

import base64
import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations.models import OrgDataKey

KEY_VERSION = 1
NONCE_BYTES = 12


class VaultUnavailable(RuntimeError):
    """The master key is not configured, so credentials can be neither stored nor read."""


class VaultError(RuntimeError):
    """A stored credential could not be decrypted (wrong key, or the data was tampered with)."""


def _master_key() -> bytes:
    secret = get_settings().credentials_master_key
    if secret is None:
        raise VaultUnavailable(
            "The credential vault is not configured (CREDENTIALS_MASTER_KEY is not set)."
        )
    return base64.b64decode(secret.get_secret_value())


def _seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def _open(key: bytes, sealed: bytes, aad: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:NONCE_BYTES], sealed[NONCE_BYTES:], aad)
    except InvalidTag as exc:
        raise VaultError("A stored credential could not be decrypted.") from exc


def _dek_aad(org_id: uuid.UUID) -> bytes:
    return f"cairn:dek:v{KEY_VERSION}:{org_id}".encode()


def _credential_aad(org_id: uuid.UUID, integration_id: uuid.UUID) -> bytes:
    return f"cairn:credential:{org_id}:{integration_id}".encode()


async def _org_key(db: AsyncSession, org_id: uuid.UUID) -> bytes:
    master = _master_key()
    row = (
        await db.execute(select(OrgDataKey).where(OrgDataKey.org_id == org_id))
    ).scalar_one_or_none()
    if row is None:
        dek = AESGCM.generate_key(bit_length=256)
        db.add(
            OrgDataKey(
                org_id=org_id,
                wrapped_key=_seal(master, dek, _dek_aad(org_id)),
                key_version=KEY_VERSION,
            )
        )
        await db.flush()
        return dek
    return _open(master, row.wrapped_key, _dek_aad(org_id))


async def encrypt_credential(
    db: AsyncSession, org_id: uuid.UUID, integration_id: uuid.UUID, secret: str
) -> bytes:
    dek = await _org_key(db, org_id)
    return _seal(dek, secret.encode(), _credential_aad(org_id, integration_id))


async def decrypt_credential(
    db: AsyncSession, org_id: uuid.UUID, integration_id: uuid.UUID, sealed: bytes
) -> str:
    dek = await _org_key(db, org_id)
    return _open(dek, sealed, _credential_aad(org_id, integration_id)).decode()


def last_four(secret: str) -> str:
    return secret[-4:] if len(secret) >= 8 else ""


def redact(text: str, *secrets: str) -> str:
    """Remove any credential that might appear in an error message before it is stored."""
    for secret in secrets:
        if secret and len(secret) >= 8:
            text = text.replace(secret, "[redacted]")
    return text
