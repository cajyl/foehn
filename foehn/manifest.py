"""Manifest dataclass for sender/receiver coordination via the Drive."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional


class TransferStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ChunkInfo:
    index: int
    file_id: str  # Google Drive file ID for this chunk
    size: int  # encrypted size in bytes
    uploaded: bool = True


@dataclass
class Manifest:
    transfer_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    filename: str = ""
    file_size: int = 0  # original file size
    file_sha256: str = ""  # SHA-256 of the original file
    chunk_size: int = 64 * 1024 * 1024  # 64 MB default
    total_chunks: int = 0
    salt: str = ""  # hex-encoded scrypt salt
    status: TransferStatus = TransferStatus.IN_PROGRESS
    chunks: list[ChunkInfo] = field(default_factory=list)
    manifest_file_id: Optional[str] = None  # Drive file ID of the manifest itself

    def to_json(self) -> str:
        d = asdict(self)
        d.pop("manifest_file_id", None)
        return json.dumps(d, indent=2)

    @classmethod
    def from_json(cls, raw: str) -> Manifest:
        d = json.loads(raw)
        d["status"] = TransferStatus(d["status"])
        d["chunks"] = [ChunkInfo(**c) for c in d["chunks"]]
        return cls(**d)
