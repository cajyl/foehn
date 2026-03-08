"""Sender — chunk, encrypt, upload pipeline with manifest coordination."""

from __future__ import annotations

import hashlib
import logging
import math
from pathlib import Path

from .crypto import derive_key, encrypt_chunk, generate_salt
from .gdrive import GDriveClient
from .manifest import ChunkInfo, Manifest, TransferStatus

log = logging.getLogger(__name__)

DEFAULT_CHUNK_SIZE = 64 * 1024 * 1024  # 64 MB


def send_file(
    filepath: str | Path,
    passphrase: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> str:
    """Upload *filepath* in encrypted chunks via Google Drive.

    Returns the transfer ID the receiver needs to download the file.
    """
    filepath = Path(filepath)
    if not filepath.is_file():
        raise FileNotFoundError(filepath)

    file_size = filepath.stat().st_size
    total_chunks = max(1, math.ceil(file_size / chunk_size))

    # Derive encryption key
    salt = generate_salt()
    key = derive_key(passphrase, salt)

    # Compute whole-file SHA-256
    sha = hashlib.sha256()
    with filepath.open("rb") as f:
        while True:
            block = f.read(1024 * 1024)
            if not block:
                break
            sha.update(block)
    file_hash = sha.hexdigest()

    # Initialise Drive client and transfer folder
    drive = GDriveClient()
    folder_id = drive.get_or_create_folder("foehn-transfers")

    manifest = Manifest(
        filename=filepath.name,
        file_size=file_size,
        file_sha256=file_hash,
        chunk_size=chunk_size,
        total_chunks=total_chunks,
        salt=salt.hex(),
    )

    # Upload initial manifest
    manifest_fid = drive.upload_json(
        manifest.to_json(), f"{manifest.transfer_id}.manifest.json", folder_id
    )
    manifest.manifest_file_id = manifest_fid
    log.info(
        "Transfer %s started — %d chunks of %d MB",
        manifest.transfer_id,
        total_chunks,
        chunk_size // (1024 * 1024),
    )

    # Upload chunks
    with filepath.open("rb") as f:
        for idx in range(total_chunks):
            raw = f.read(chunk_size)
            encrypted = encrypt_chunk(raw, key)

            chunk_name = f"{manifest.transfer_id}.chunk.{idx:06d}"
            fid = drive.upload_bytes(encrypted, chunk_name, folder_id)

            manifest.chunks.append(
                ChunkInfo(index=idx, file_id=fid, size=len(encrypted))
            )
            drive.update_json(manifest_fid, manifest.to_json())

            log.info(
                "Chunk %d/%d uploaded (%d bytes encrypted)",
                idx + 1,
                total_chunks,
                len(encrypted),
            )

    # Mark transfer as complete
    manifest.status = TransferStatus.COMPLETED
    drive.update_json(manifest_fid, manifest.to_json())
    log.info("Transfer %s complete.", manifest.transfer_id)

    return manifest.transfer_id
