"""MinIO S3 object storage adapter for event cover visuals."""
from __future__ import annotations

import asyncio
import os
import uuid

import boto3
from botocore.client import Config

from catalog.domain.ports import ObjectStoragePort


class MinIOStorageAdapter(ObjectStoragePort):
    def __init__(self) -> None:
        self.endpoint = os.getenv("MINIO_ENDPOINT", "http://minio:9000").rstrip("/")
        self.public_url = os.getenv("MINIO_PUBLIC_URL", "http://localhost:9000").rstrip("/")
        self.bucket = os.getenv("MINIO_BUCKET", "eventhub")
        self.access_key = os.getenv("MINIO_ACCESS_KEY", "eventhub_minio")
        self.secret_key = os.getenv("MINIO_SECRET_KEY", "eventhub_minio_secret")
        self._client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(signature_version="s3v4"),
            region_name="us-east-1",
        )

    async def upload_event_image(
        self, event_id: str, filename: str, content: bytes, content_type: str
    ) -> str:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
        object_key = f"events/{event_id}/{uuid.uuid4().hex}.{ext}"

        def _put() -> None:
            self._client.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=content,
                ContentType=content_type or "image/jpeg",
            )

        await asyncio.to_thread(_put)
        return f"{self.public_url}/{self.bucket}/{object_key}"
