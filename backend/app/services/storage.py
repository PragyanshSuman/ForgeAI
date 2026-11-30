"""Artifact storage abstraction.

* LocalStorage - files under STORAGE_DIR/<run_id>/... (development, or a Render persistent disk).
* S3Storage    - any S3-compatible bucket (AWS S3, Cloudflare R2, MinIO). Files are mirrored to a local
                 cache because parsers need real paths; the bucket is the source of truth, so runs survive
                 restarts on hosts with ephemeral filesystems.
"""
from __future__ import annotations

import io
import json
import logging
import shutil
import zipfile
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.core.errors import NotFoundError, ValidationFailed
from app.core.jsonutil import dumps

log = logging.getLogger("forgeai.storage")


def _check_rel(rel: str) -> str:
    rel = rel.replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise ValidationFailed(f"invalid artifact path: {rel!r}")
    return rel


def _check_run(run_id: str) -> str:
    if not run_id or not all(c.isalnum() or c in "-_" for c in run_id):
        raise ValidationFailed("invalid run id")
    return run_id


class Storage(ABC):
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def local_dir(self, run_id: str) -> Path:
        p = self.root / _check_run(run_id)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @abstractmethod
    def put(self, run_id: str, rel: str, data: bytes) -> None: ...

    @abstractmethod
    def get(self, run_id: str, rel: str) -> bytes: ...

    @abstractmethod
    def exists(self, run_id: str, rel: str) -> bool: ...

    @abstractmethod
    def list(self, run_id: str) -> list[str]: ...

    @abstractmethod
    def materialize(self, run_id: str, prefix: str = "") -> Path:
        """Ensure files under prefix exist locally; return the local run directory."""

    @abstractmethod
    def delete_run(self, run_id: str) -> None: ...

    @abstractmethod
    def list_run_ids(self) -> list[str]: ...

    # helpers
    def put_json(self, run_id: str, rel: str, obj: Any) -> None:
        if hasattr(obj, "model_dump"):
            obj = obj.model_dump(mode="json")
        self.put(run_id, rel, dumps(obj).encode("utf-8"))

    def get_json(self, run_id: str, rel: str) -> Any:
        return json.loads(self.get(run_id, rel).decode("utf-8"))

    def put_text(self, run_id: str, rel: str, text: str) -> None:
        self.put(run_id, rel, text.encode("utf-8"))

    def zip_run(self, run_id: str, exclude_prefixes: tuple[str, ...] = ("work/",)) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in self.list(run_id):
                if rel.startswith(exclude_prefixes):
                    continue
                zf.writestr(f"{run_id}/{rel}", self.get(run_id, rel))
        return buf.getvalue()


class LocalStorage(Storage):
    def _path(self, run_id: str, rel: str) -> Path:
        return self.local_dir(run_id) / _check_rel(rel)

    def put(self, run_id: str, rel: str, data: bytes) -> None:
        p = self._path(run_id, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(p)

    def get(self, run_id: str, rel: str) -> bytes:
        p = self._path(run_id, rel)
        if not p.is_file():
            raise NotFoundError(f"artifact not found: {rel}")
        return p.read_bytes()

    def exists(self, run_id: str, rel: str) -> bool:
        return self._path(run_id, rel).is_file()

    def list(self, run_id: str) -> list[str]:
        base = self.root / _check_run(run_id)
        if not base.exists():
            return []
        return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file() and not p.name.endswith(".tmp"))

    def materialize(self, run_id: str, prefix: str = "") -> Path:
        return self.local_dir(run_id)

    def delete_run(self, run_id: str) -> None:
        shutil.rmtree(self.root / _check_run(run_id), ignore_errors=True)

    def list_run_ids(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if p.is_dir())


class S3Storage(LocalStorage):
    def __init__(self, root: Path):
        super().__init__(root)
        s = get_settings()
        try:
            import boto3
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("STORAGE_BACKEND=s3 requires boto3") from e
        if not s.s3_bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 requires S3_BUCKET")
        self.bucket = s.s3_bucket
        self.prefix = s.s3_prefix.strip("/")
        self.client = boto3.client("s3", endpoint_url=s.s3_endpoint_url, region_name=s.s3_region,
                                   aws_access_key_id=s.s3_access_key_id, aws_secret_access_key=s.s3_secret_access_key)

    def _key(self, run_id: str, rel: str) -> str:
        return f"{self.prefix}/{_check_run(run_id)}/{_check_rel(rel)}"

    def put(self, run_id: str, rel: str, data: bytes) -> None:
        super().put(run_id, rel, data)
        self.client.put_object(Bucket=self.bucket, Key=self._key(run_id, rel), Body=data)

    def get(self, run_id: str, rel: str) -> bytes:
        if super().exists(run_id, rel):
            return super().get(run_id, rel)
        try:
            data = self.client.get_object(Bucket=self.bucket, Key=self._key(run_id, rel))["Body"].read()
        except self.client.exceptions.NoSuchKey as e:
            raise NotFoundError(f"artifact not found: {rel}") from e
        LocalStorage.put(self, run_id, rel, data)
        return data

    def exists(self, run_id: str, rel: str) -> bool:
        if super().exists(run_id, rel):
            return True
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(run_id, rel))
            return True
        except Exception:
            return False

    def list(self, run_id: str) -> list[str]:
        pre = f"{self.prefix}/{_check_run(run_id)}/"
        keys: list[str] = []
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=pre):
            keys += [o["Key"][len(pre):] for o in page.get("Contents", [])]
        return sorted(set(keys) | set(super().list(run_id)))

    def materialize(self, run_id: str, prefix: str = "") -> Path:
        for rel in self.list(run_id):
            if rel.startswith(prefix) and not LocalStorage.exists(self, run_id, rel):
                self.get(run_id, rel)
        return self.local_dir(run_id)

    def delete_run(self, run_id: str) -> None:
        for rel in self.list(run_id):
            self.client.delete_object(Bucket=self.bucket, Key=self._key(run_id, rel))
        super().delete_run(run_id)

    def list_run_ids(self) -> list[str]:
        ids: set[str] = set()
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=f"{self.prefix}/",
                                                                          Delimiter="/"):
            ids.update(cp["Prefix"][len(self.prefix) + 1:].strip("/") for cp in page.get("CommonPrefixes", []))
        return sorted(ids | set(super().list_run_ids()))


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage(s.storage_dir)
    return LocalStorage(s.storage_dir)
