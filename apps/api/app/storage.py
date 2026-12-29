"""Provider-independent object storage. S3 (Silo/AWS) or local disk fallback."""
from pathlib import Path

from app.core.config import get_settings


class StorageBackend:
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: raise NotImplementedError
    def get(self, key: str) -> bytes: raise NotImplementedError
    def delete(self, key: str) -> None: raise NotImplementedError

class S3Storage(StorageBackend):
    def __init__(self):
        import boto3
        s = get_settings()
        self.bucket = s.s3_bucket
        self.client = boto3.client("s3", endpoint_url=s.s3_endpoint, aws_access_key_id=s.s3_access_key, aws_secret_access_key=s.s3_secret_key)
        try: self.client.head_bucket(Bucket=self.bucket)
        except Exception:
            try: self.client.create_bucket(Bucket=self.bucket)
            except Exception: pass
    def put(self, key, data, content_type="application/octet-stream"):
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
    def get(self, key): return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
    def delete(self, key):
        try: self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception: pass

class LocalStorage(StorageBackend):
    def __init__(self): self.root = Path(get_settings().local_storage_dir); self.root.mkdir(parents=True, exist_ok=True)
    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents: raise ValueError("Invalid storage key")
        return p
    def put(self, key, data, content_type="application/octet-stream"):
        p = self._path(key); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    def get(self, key): return self._path(key).read_bytes()
    def delete(self, key):
        try: self._path(key).unlink(missing_ok=True)
        except Exception: pass

_cache: StorageBackend | None = None
def get_storage() -> StorageBackend:
    global _cache
    if _cache is None:
        _cache = LocalStorage() if get_settings().storage_backend == "local" else S3Storage()
    return _cache
def reset_storage() -> None:
    global _cache; _cache = None
