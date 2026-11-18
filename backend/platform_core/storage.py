from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Protocol

from platform_core.errors import PlatformError
from platform_core.platform_config import PlatformConfig
from platform_core.settings import Settings


class ObjectStore(Protocol):
    native_presign: bool

    def put_stream(self, key: str, chunks, max_bytes: int) -> tuple[int, str]: ...

    def read_prefix(self, key: str, max_bytes: int) -> bytes: ...

    def size(self, key: str) -> int: ...

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...

    def copy(self, source_key: str, dest_key: str) -> None: ...

    def presign_put(self, key: str, expires_seconds: int = 3600) -> str: ...

    def sha256(self, key: str) -> str: ...


class LocalStorage:
    native_presign = False

    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if not key or ".." in key.split("/"):
            raise PlatformError(400, "Object key is not valid.")
        path = (self.root / key).resolve()
        if not str(path).startswith(str(self.root.resolve())):
            raise PlatformError(400, "Object key is not valid.")
        return path

    def put_stream(self, key: str, chunks, max_bytes: int) -> tuple[int, str]:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("wb") as handle:
                for chunk in chunks:
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > max_bytes:
                        raise PlatformError(413, "The file is larger than the upload limit.")
                    digest.update(chunk)
                    handle.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return size, digest.hexdigest()

    def read_prefix(self, key: str, max_bytes: int) -> bytes:
        path = self._path(key)
        with path.open("rb") as handle:
            return handle.read(max_bytes)

    def size(self, key: str) -> int:
        return self._path(key).stat().st_size

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def copy(self, source_key: str, dest_key: str) -> None:
        source = self._path(source_key)
        if not source.is_file():
            raise PlatformError(404, "The source file was not found.")
        dest = self._path(dest_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)

    def presign_put(self, key: str, expires_seconds: int = 3600) -> str:
        raise PlatformError(500, "Local storage does not issue native upload URLs.")

    def sha256(self, key: str) -> str:
        digest = hashlib.sha256()
        with self._path(key).open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()


class S3Storage:
    """S3-compatible store. The client is opened on the first call so import does not need a running server."""

    native_presign = True

    def __init__(self, settings: Settings):
        self.settings = settings
        self.bucket = settings.s3_bucket
        self._boto = None
        self._bucket_ready = False

    def _client(self):
        if self._boto is None:
            if not self.settings.s3_access_key or not self.settings.s3_secret_key:
                raise PlatformError(500, "Object storage keys are missing from the environment.")
            import boto3
            from botocore.client import Config

            self._boto = boto3.client(
                "s3",
                endpoint_url=self.settings.s3_endpoint_url or None,
                aws_access_key_id=self.settings.s3_access_key,
                aws_secret_access_key=self.settings.s3_secret_key,
                region_name=self.settings.s3_region,
                config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
            )
        if not self._bucket_ready:
            from botocore.exceptions import ClientError

            try:
                self._boto.head_bucket(Bucket=self.bucket)
            except ClientError:
                self._boto.create_bucket(Bucket=self.bucket)
            self._bucket_ready = True
        return self._boto

    def put_stream(self, key: str, chunks, max_bytes: int) -> tuple[int, str]:
        import tempfile

        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            tmp = Path(handle.name)
            try:
                for chunk in chunks:
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > max_bytes:
                        raise PlatformError(413, "The file is larger than the upload limit.")
                    digest.update(chunk)
                    handle.write(chunk)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
        try:
            self._client().upload_file(str(tmp), self.bucket, key)
        finally:
            tmp.unlink(missing_ok=True)
        return size, digest.hexdigest()

    def read_prefix(self, key: str, max_bytes: int) -> bytes:
        response = self._client().get_object(Bucket=self.bucket, Key=key, Range=f"bytes=0-{max_bytes - 1}")
        return response["Body"].read()

    def size(self, key: str) -> int:
        response = self._client().head_object(Bucket=self.bucket, Key=key)
        return int(response["ContentLength"])

    def get(self, key: str) -> bytes:
        response = self._client().get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def delete(self, key: str) -> None:
        self._client().delete_object(Bucket=self.bucket, Key=key)

    def copy(self, source_key: str, dest_key: str) -> None:
        self._client().copy_object(
            Bucket=self.bucket,
            CopySource={"Bucket": self.bucket, "Key": source_key},
            Key=dest_key,
        )

    def presign_put(self, key: str, expires_seconds: int = 3600) -> str:
        return self._client().generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_seconds,
        )

    def sha256(self, key: str) -> str:
        digest = hashlib.sha256()
        body = self._client().get_object(Bucket=self.bucket, Key=key)["Body"]
        while True:
            chunk = body.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        return digest.hexdigest()


def build_storage(settings: Settings, config: PlatformConfig) -> ObjectStore:
    backend = config.storage.backend
    if backend == "local":
        return LocalStorage(settings.storage_local_path)
    if backend in {"minio", "s3"}:
        return S3Storage(settings)
    raise PlatformError(500, f"Storage backend '{backend}' is not supported.")
