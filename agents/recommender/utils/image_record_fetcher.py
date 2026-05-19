"""Standalone ImageRecord fetcher.

Given an ImageRecord payload, fetches remote images (AWS/GCP) into a local
directory using a flat filename (no remote key path structure).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
from pathlib import Path
from recommender.graph_schema import ImageRecord
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel


# class ImageRecord(BaseModel):
#     image_id: str
#     image_path: str
#     image_dimension: tuple[int, int] = (0, 0)  # width, height
#     image_base64: Any = None
#     image_source: Literal["aws", "gcp", "local"] = "local"
#     image_hash: Any = None
#     image_analysed: bool = False


def _parse_cloud_uri(uri: str) -> tuple[str, str]:
    parsed = urlparse(uri)
    bucket = parsed.netloc
    key = parsed.path.lstrip("/")
    if not bucket or not key:
        raise ValueError(f"Invalid cloud URI: {uri}")
    return bucket, key


def _guess_extension(image_path: str, content_type: str | None = None) -> str:
    if content_type:
        ext = mimetypes.guess_extension(content_type)
        if ext:
            return ext
    parsed = urlparse(image_path)
    name = Path(parsed.path).name
    ext = Path(name).suffix
    return ext if ext else ".img"


def _target_file(record: ImageRecord, output_dir: Path, content_type: str | None = None) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = _guess_extension(record.image_path, content_type)
    safe_id = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in record.image_id)
    return output_dir / f"{safe_id}{ext}"


def _download_aws(record: ImageRecord, target: Path) -> Path:
    import boto3

    bucket, key = _parse_cloud_uri(record.image_path)
    s3 = boto3.client(
        "s3",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION"),
    )
    s3.download_file(bucket, key, str(target))
    return target


def _download_gcp(record: ImageRecord, target: Path) -> Path:
    from google.cloud import storage

    bucket, key = _parse_cloud_uri(record.image_path)
    client = storage.Client(project=os.getenv("GCP_PROJECT_ID") or None)
    blob = client.bucket(bucket).blob(key)
    blob.download_to_filename(str(target))
    return target


def _download_http(record: ImageRecord, target: Path) -> Path:
    with httpx.Client(timeout=60) as client:
        resp = client.get(record.image_path)
        resp.raise_for_status()
        target.write_bytes(resp.content)
    return target


def fetch_image_to_local(record: ImageRecord, output_dir: str | Path | None = None) -> Path:
    """Fetch image based on ImageRecord and return local path.

    - local source: returns existing local path as-is.
    - aws/gcp source: downloads to output_dir (or current directory).
    - no remote path folders are recreated; stored as <image_id>.<ext>.
    """
    if record.image_source == "local":
        return Path(record.image_path).expanduser().resolve()

    base_dir = Path(output_dir).expanduser().resolve() if output_dir else Path.cwd()
    target = _target_file(record, base_dir)

    if record.image_source == "aws":
        if record.image_path.startswith("s3://"):
            return _download_aws(record, target)
        return _download_http(record, target)

    if record.image_source == "gcp":
        if record.image_path.startswith("gs://"):
            return _download_gcp(record, target)
        return _download_http(record, target)

    raise ValueError(f"Unsupported image_source: {record.image_source}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch ImageRecord image to local file")
    parser.add_argument("--record-json", required=True, help="JSON string for ImageRecord")
    parser.add_argument(
        "--output-dir",
        default=".",
        help="Local directory to store downloaded image (default: current directory)",
    )
    args = parser.parse_args()

    record = ImageRecord.model_validate(json.loads(args.record_json))
    local_path = fetch_image_to_local(record, output_dir=args.output_dir)
    print(str(local_path))


if __name__ == "__main__":
    main()

