"""Checks the S3 settings: writes a small test file, reads it back, and reports.

    python -m scripts.check_s3

Needs STORAGE_BACKEND=s3, S3_BUCKET, AWS_REGION and the access keys in .env.
The test file stays at tenants/_healthcheck/s3_check.txt (the app key cannot delete).
"""

import sys
from datetime import UTC, datetime

from app.core.config import get_settings
from app.core.file_storage import S3FileStorage, get_storage

KEY = "tenants/_healthcheck/s3_check.txt"


def main() -> int:
    s = get_settings()
    if s.storage_backend != "s3":
        print("STORAGE_BACKEND is not 's3' in .env; nothing to check.")
        return 1
    storage = get_storage()
    assert isinstance(storage, S3FileStorage)
    body = f"s3 check {datetime.now(UTC).isoformat()}".encode()
    try:
        storage.save(KEY, body, "text/plain")
        ok = storage.load(KEY) == body
    except Exception as e:  # show the AWS reason, never the keys
        print(f"S3 check FAILED: {type(e).__name__}: {e}")
        return 1
    print(f"bucket {s.s3_bucket} in {s.aws_region}: write and read {'OK' if ok else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
