"""Centralized object-storage boundary.

Business logic should call this service rather than using a boto3/R2 client
directly. The API layer must enforce authorization *before* calling any
storage method.

Two implementations live here:

* ``LocalStorage`` — writes under a directory on disk. Good for development
  and for a small self-hosted deployment.
* ``R2Storage`` — Cloudflare R2 through the S3-compatible API (boto3).

Pick one with ``STORAGE_BACKEND`` (``local`` or ``r2``). R2 credentials are
read from the environment and never leave the server.
"""

from __future__ import annotations

import os
import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import AsyncIterator

# Uploads are capped so a single request cannot fill the bucket.
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))


class StorageService(ABC):
    """The contract every storage backend must satisfy."""

    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Store ``data`` under ``key``, replacing an existing object."""

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Return the object's bytes; raise ``StorageError`` if it is missing."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Remove an object. Removing a missing key is not an error."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Whether an object is stored under ``key``."""


class StorageError(Exception):
    """Raised when the storage backend cannot fulfil a request."""


class LocalStorage(StorageService):
    """Filesystem-backed storage, rooted at ``STORAGE_DIR``."""

    def __init__(self, root: str | Path | None = None) -> None:
        raw = root or os.getenv("STORAGE_DIR", "").strip() or "storage"
        self.root = Path(raw).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, key: str) -> Path:
        # Reject absolute or parent-traversing keys outright.
        if not key or key.startswith("/") or ".." in Path(key).parts:
            raise StorageError("非法的对象路径。")
        target = (self.root / key).resolve()
        if self.root not in target.parents and target != self.root:
            raise StorageError("非法的对象路径。")
        return target

    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        if len(data) > MAX_UPLOAD_BYTES:
            raise StorageError("文件太大了。")
        target = self._path_for(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    async def get(self, key: str) -> bytes:
        target = self._path_for(key)
        if not target.is_file():
            raise StorageError("对象不存在。")
        return target.read_bytes()

    async def delete(self, key: str) -> None:
        target = self._path_for(key)
        if target.is_file():
            target.unlink()

    async def exists(self, key: str) -> bool:
        return self._path_for(key).is_file()


class R2Storage(StorageService):
    """Cloudflare R2 through its S3-compatible endpoint."""

    def __init__(self) -> None:
        account = os.getenv("R2_ACCOUNT_ID", "").strip()
        access_key = os.getenv("R2_ACCESS_KEY_ID", "").strip()
        secret_key = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
        self.bucket = os.getenv("R2_BUCKET_NAME", "").strip()
        endpoint = os.getenv("R2_ENDPOINT_URL", "").strip()

        if not endpoint and account:
            endpoint = f"https://{account}.r2.cloudflarestorage.com"

        missing = [
            name
            for name, value in (
                ("R2_ACCESS_KEY_ID", access_key),
                ("R2_SECRET_ACCESS_KEY", secret_key),
                ("R2_BUCKET_NAME", self.bucket),
                ("R2_ENDPOINT_URL", endpoint),
            )
            if not value
        ]
        if missing:
            raise StorageError("R2 配置不完整，缺少：" + ", ".join(missing))

        try:
            import boto3  # imported lazily so local dev does not need it
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise StorageError("未安装 boto3，无法使用 R2。") from exc

        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="auto",
        )

        # Optional key prefix inside the bucket (e.g. "do-no-delete").
        self.prefix = os.getenv("R2_PREFIX", "").strip().strip("/")

    def _full_key(self, key: str) -> str:
        key = key.lstrip("/")
        return f"{self.prefix}/{key}" if self.prefix else key

    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        if len(data) > MAX_UPLOAD_BYTES:
            raise StorageError("文件太大了。")
        try:
            self._client.put_object(
                Bucket=self.bucket, Key=self._full_key(key),
                Body=data, ContentType=content_type
            )
        except Exception as exc:  # boto3 raises botocore exceptions
            raise StorageError("写入 R2 失败。") from exc

    async def get(self, key: str) -> bytes:
        try:
            obj = self._client.get_object(Bucket=self.bucket, Key=self._full_key(key))
            return obj["Body"].read()
        except Exception as exc:
            raise StorageError("对象不存在或无法读取。") from exc

    async def delete(self, key: str) -> None:
        try:
            self._client.delete_object(Bucket=self.bucket, Key=self._full_key(key))
        except Exception as exc:
            raise StorageError("删除 R2 对象失败。") from exc

    async def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self.bucket, Key=self._full_key(key))
            return True
        except Exception:
            return False


def build_storage() -> StorageService:
    """Return the configured storage backend (``local`` or ``r2``)."""
    backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    if backend == "r2":
        return R2Storage()
    return LocalStorage()


def new_object_key(prefix: str, filename: str) -> str:
    """Build a collision-free object key, keeping the file extension."""
    safe_ext = ""
    if "." in filename:
        ext = filename.rsplit(".", 1)[1]
        if ext and ext.isalnum() and len(ext) <= 10:
            safe_ext = "." + ext.lower()
    return f"{prefix}/{uuid.uuid4().hex}{safe_ext}"
