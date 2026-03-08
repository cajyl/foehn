"""Receiver — poll manifest, download chunks in pipeline, decrypt, reassemble."""

from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path

from .crypto import derive_key, decrypt_chunk
from .gdrive import GDriveClient
from .manifest import Manifest, TransferStatus

log = logging.getLogger(__name__)

POLL_INTERVAL = 3  # seconds


def receive_file(
    transfer_id: str,
    passphrase: str,
    output_dir: str | Path = ".",
) -> Path:
    """Download and reassemble a transfer identified by *transfer_id*.

    Returns the path to the reconstructed file.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    drive = GDriveClient()
    folder_id = drive.get_or_create_folder("foehn-transfers")

    # Locate the manifest
    manifest_fid = drive.find_file(f"{transfer_id}.manifest.json", folder_id)
    if not manifest_fid:
        raise FileNotFoundError(
            f"No manifest found for transfer {transfer_id}"
        )

    # Poll and download chunks as they become available
    downloaded: set[int] = set()
    chunks_data: dict[int, bytes] = {}

    while True:
        raw = drive.download_json(manifest_fid)
        manifest = Manifest.from_json(raw)

        # Derive key once we have the salt
        salt = bytes.fromhex(manifest.salt)
        key = derive_key(passphrase, salt)

        # Download any new chunks
        for chunk in manifest.chunks:
            if chunk.index in downloaded:
                continue
            log.info(
                "Downloading chunk %d/%d…",
                chunk.index + 1,
                manifest.total_chunks,
            )
            encrypted = drive.download_bytes(chunk.file_id)
            plaintext = decrypt_chunk(encrypted, key)
            chunks_data[chunk.index] = plaintext
            downloaded.add(chunk.index)

            # Cleanup: delete the chunk from Drive
            drive.delete(chunk.file_id)
            log.info("Chunk %d downloaded and cleaned up.", chunk.index + 1)

        if manifest.status == TransferStatus.COMPLETED:
            if len(downloaded) == manifest.total_chunks:
                break

        log.debug("Waiting for more chunks…")
        time.sleep(POLL_INTERVAL)

    # Reassemble
    out_path = output_dir / manifest.filename
    sha = hashlib.sha256()
    with out_path.open("wb") as f:
        for idx in range(manifest.total_chunks):
            data = chunks_data[idx]
            f.write(data)
            sha.update(data)

    # Verify integrity
    if sha.hexdigest() != manifest.file_sha256:
        out_path.unlink()
        raise ValueError(
            "SHA-256 mismatch — file may be corrupted or passphrase is wrong"
        )

    # Cleanup manifest from Drive
    drive.delete(manifest_fid)
    log.info("Transfer %s received and verified: %s", transfer_id, out_path)

    return out_path
