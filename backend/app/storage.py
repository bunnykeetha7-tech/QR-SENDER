"""Private object storage adapter. Local disk remains available for development."""
from pathlib import Path
from .config import settings

def _local_path(key: str) -> Path:
    legacy_path = Path(key)
    if legacy_path.is_absolute() or legacy_path.is_file():
        return legacy_path
    return Path(settings.storage_dir) / key


def _client():
    if settings.storage_provider.lower() != "r2":
        raise RuntimeError("R2 is not configured")
    import boto3
    from botocore.config import Config
    return boto3.client(
        "s3",
        endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        config=Config(signature_version="s3v4", retries={"max_attempts": 4, "mode": "standard"}),
    )


def put_file(source: Path, key: str) -> None:
    if settings.storage_provider.lower() == "r2":
        _client().upload_file(str(source), settings.r2_bucket_name, key)
    else:
        destination = Path(settings.storage_dir) / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.replace(destination)


def read_bytes(key: str) -> bytes:
    if settings.storage_provider.lower() == "r2":
        return _client().get_object(Bucket=settings.r2_bucket_name, Key=key)["Body"].read()
    return _local_path(key).read_bytes()


def exists(key: str) -> bool:
    if settings.storage_provider.lower() == "r2":
        try:
            _client().head_object(Bucket=settings.r2_bucket_name, Key=key)
            return True
        except Exception as exc:
            if getattr(exc, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return False
            raise
    return _local_path(key).is_file()


def delete(key: str) -> None:
    if settings.storage_provider.lower() == "r2":
        _client().delete_object(Bucket=settings.r2_bucket_name, Key=key)
    else:
        _local_path(key).unlink(missing_ok=True)
