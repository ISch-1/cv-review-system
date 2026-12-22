"""File storage for CVs, templates and reports.

Files are stored under opaque keys (never the candidate's name). Locally they live in a
folder; in Azure they go to a private Blob Storage container, reached with the app's
managed identity (no storage key in configuration).
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Protocol

from .config import Settings


class FileStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


def new_key(kind: str, suffix: str) -> str:
    return f"{kind}/{uuid.uuid4().hex}{suffix}"


class LocalFileStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("invalid storage key")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class AzureBlobStore:
    def __init__(self, settings: Settings):
        from azure.storage.blob import BlobServiceClient

        if settings.azure_storage_connection_string:
            service = BlobServiceClient.from_connection_string(
                settings.azure_storage_connection_string.get_secret_value())
        else:
            from azure.identity import DefaultAzureCredential

            service = BlobServiceClient(settings.azure_storage_account_url,
                                        credential=DefaultAzureCredential())
        self.container = service.get_container_client(settings.azure_storage_container)

    def put(self, key: str, data: bytes) -> None:
        self.container.upload_blob(key, data, overwrite=True)

    def get(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()

    def delete(self, key: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            self.container.delete_blob(key)
        except ResourceNotFoundError:
            pass


def make_store(settings: Settings) -> FileStore:
    if settings.azure_storage_account_url or settings.azure_storage_connection_string:
        return AzureBlobStore(settings)
    return LocalFileStore(settings.storage_dir)
