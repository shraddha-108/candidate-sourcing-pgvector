"""Where original resume files are kept.

Development uses a local folder; production uses a private S3 bucket.
Both expose the same methods, so the rest of the code does not care.
"""

from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class FileStorage(Protocol):
    def save(self, key: str, data: bytes, content_type: str) -> None: ...
    def load(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, keys: list[str]) -> list[str]:
        """Delete files; returns the keys that could NOT be deleted (missing files count as deleted)."""
        ...


class LocalFileStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):  # never write outside the storage folder
            raise ValueError(f"Invalid storage key: {key}")
        return path

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, keys: list[str]) -> list[str]:
        for key in keys:
            self._path(key).unlink(missing_ok=True)
        return []


class S3FileStorage:
    """Private S3 bucket. Encryption at rest comes from the bucket's default
    encryption setting, so no key choice is needed here."""

    def __init__(self, bucket: str, region: str, access_key_id: str | None, secret_access_key: str | None) -> None:
        import boto3  # imported here so local development does not need AWS set up

        if not bucket:
            raise ValueError("S3_BUCKET must be set when STORAGE_BACKEND=s3")
        self.bucket = bucket
        # Keys from .env when given; otherwise boto3's usual sources (an IAM role on the
        # server, or ~/.aws/credentials), which is the better choice in production.
        self.client = boto3.client(
            "s3",
            region_name=region,
            aws_access_key_id=access_key_id or None,
            aws_secret_access_key=secret_access_key or None,
        )

    def save(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def load(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def delete(self, keys: list[str]) -> list[str]:
        """Up to 1,000 files per S3 request. Needs s3:DeleteObject on the bucket."""
        from botocore.exceptions import ClientError

        failed: list[str] = []
        for start in range(0, len(keys), 1000):
            batch = keys[start:start + 1000]
            try:
                result = self.client.delete_objects(
                    Bucket=self.bucket, Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True}
                )
                failed += [e["Key"] for e in result.get("Errors", [])]
            except ClientError:
                failed += batch
        return failed


@lru_cache
def get_storage() -> FileStorage:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3FileStorage(s.s3_bucket, s.aws_region, s.aws_access_key_id, s.aws_secret_access_key)
    return LocalFileStorage(s.local_storage_dir)


def resume_key(tenant_id: str, file_id: str, extension: str) -> str:
    return f"tenants/{tenant_id}/resumes/{file_id}{extension}"
