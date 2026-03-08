"""AES-256-GCM chunk encryption with scrypt key derivation."""

from __future__ import annotations

import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

SALT_LEN = 32
NONCE_LEN = 12
KEY_LEN = 32  # 256 bits


def derive_key(passphrase: str, salt: bytes) -> bytes:
    """Derive a 256-bit key from *passphrase* using scrypt."""
    kdf = Scrypt(salt=salt, length=KEY_LEN, n=2**17, r=8, p=1)
    return kdf.derive(passphrase.encode("utf-8"))


def generate_salt() -> bytes:
    return secrets.token_bytes(SALT_LEN)


def encrypt_chunk(data: bytes, key: bytes) -> bytes:
    """Encrypt *data* with AES-256-GCM.

    Returns ``nonce || ciphertext || tag`` (nonce is prepended).
    """
    nonce = os.urandom(NONCE_LEN)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, data, None)  # ct includes the 16-byte tag
    return nonce + ct


def decrypt_chunk(blob: bytes, key: bytes) -> bytes:
    """Decrypt a blob produced by :func:`encrypt_chunk`."""
    nonce = blob[:NONCE_LEN]
    ct = blob[NONCE_LEN:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct, None)
