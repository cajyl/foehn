"""Google Drive API v3 client — OAuth2 auth, resumable upload, retry."""

from __future__ import annotations

import io
import json
import logging
import time
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaIoBaseDownload

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CONFIG_DIR = Path.home() / ".foehn"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"
TOKEN_FILE = CONFIG_DIR / "token.json"

MAX_RETRIES = 5
BACKOFF_BASE = 2  # seconds


def _get_credentials() -> Credentials:
    """Load or create OAuth2 credentials."""
    creds: Optional[Credentials] = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError(
                f"Place your Google OAuth credentials at {CREDENTIALS_FILE}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(CREDENTIALS_FILE), SCOPES
        )
        creds = flow.run_local_server(port=0)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json())
    return creds


class GDriveClient:
    """Thin wrapper around the Drive v3 API for Foehn's needs."""

    def __init__(self) -> None:
        creds = _get_credentials()
        self._service = build("drive", "v3", credentials=creds)

    # -- folder management ---------------------------------------------------

    def get_or_create_folder(self, name: str) -> str:
        """Return folder ID, creating it if it doesn't exist."""
        query = (
            f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' "
            "and trashed = false"
        )
        results = (
            self._service.files()
            .list(q=query, spaces="drive", fields="files(id)")
            .execute()
        )
        files = results.get("files", [])
        if files:
            return files[0]["id"]
        meta = {
            "name": name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        folder = self._service.files().create(body=meta, fields="id").execute()
        return folder["id"]

    # -- upload --------------------------------------------------------------

    def upload_bytes(
        self,
        data: bytes,
        filename: str,
        folder_id: str,
        mime: str = "application/octet-stream",
    ) -> str:
        """Upload *data* as a file in *folder_id*. Returns the file ID."""
        meta = {"name": filename, "parents": [folder_id]}
        media = MediaIoBaseUpload(
            io.BytesIO(data), mimetype=mime, resumable=True
        )
        return self._upload_with_retry(meta, media)

    def upload_json(self, content: str, filename: str, folder_id: str) -> str:
        """Upload a JSON string. Returns the file ID."""
        return self.upload_bytes(
            content.encode(), filename, folder_id, mime="application/json"
        )

    def update_json(self, file_id: str, content: str) -> None:
        """Overwrite an existing JSON file by *file_id*."""
        media = MediaIoBaseUpload(
            io.BytesIO(content.encode()),
            mimetype="application/json",
            resumable=True,
        )
        for attempt in range(MAX_RETRIES):
            try:
                self._service.files().update(
                    fileId=file_id, media_body=media
                ).execute()
                return
            except Exception:
                if attempt == MAX_RETRIES - 1:
                    raise
                _backoff(attempt)

    # -- download ------------------------------------------------------------

    def download_bytes(self, file_id: str) -> bytes:
        """Download file contents by *file_id*."""
        for attempt in range(MAX_RETRIES):
            try:
                request = self._service.files().get_media(fileId=file_id)
                buf = io.BytesIO()
                downloader = MediaIoBaseDownload(buf, request)
                done = False
                while not done:
                    _, done = downloader.next_chunk()
                return buf.getvalue()
            except Exception:
                if attempt == MAX_RETRIES - 1:
                    raise
                _backoff(attempt)
        return b""  # unreachable, keeps type-checkers happy

    def download_json(self, file_id: str) -> str:
        return self.download_bytes(file_id).decode()

    # -- delete --------------------------------------------------------------

    def delete(self, file_id: str) -> None:
        """Permanently delete a file."""
        for attempt in range(MAX_RETRIES):
            try:
                self._service.files().delete(fileId=file_id).execute()
                return
            except Exception:
                if attempt == MAX_RETRIES - 1:
                    raise
                _backoff(attempt)

    # -- list ----------------------------------------------------------------

    def find_file(self, name: str, folder_id: str) -> Optional[str]:
        """Find a file by *name* inside *folder_id*. Returns file ID or None."""
        query = f"name = '{name}' and '{folder_id}' in parents and trashed = false"
        results = (
            self._service.files()
            .list(q=query, spaces="drive", fields="files(id)")
            .execute()
        )
        files = results.get("files", [])
        return files[0]["id"] if files else None

    # -- internals -----------------------------------------------------------

    def _upload_with_retry(self, meta: dict, media: MediaIoBaseUpload) -> str:
        for attempt in range(MAX_RETRIES):
            try:
                result = (
                    self._service.files()
                    .create(body=meta, media_body=media, fields="id")
                    .execute()
                )
                return result["id"]
            except Exception:
                if attempt == MAX_RETRIES - 1:
                    raise
                _backoff(attempt)
        return ""  # unreachable


def _backoff(attempt: int) -> None:
    delay = BACKOFF_BASE ** (attempt + 1)
    log.warning("Retrying in %ds (attempt %d)…", delay, attempt + 1)
    time.sleep(delay)
