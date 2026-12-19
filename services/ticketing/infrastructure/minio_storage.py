"""MinIO S3 reader adapter for ticket QR codes and PDFs."""
from __future__ import annotations

import asyncio
import os

import boto3
from botocore.client import Config

from shared.problem import ProblemError
from ticketing.domain.ports import TicketAssetStoragePort


class MinIOTicketStorageAdapter(TicketAssetStoragePort):
    def __init__(self) -> None:
        self.endpoint = os.getenv("MINIO_ENDPOINT", "http://minio:9000").rstrip("/")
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

    async def get_object(self, object_key: str) -> tuple[bytes, str]:
        def _fetch() -> tuple[bytes, str]:
            resp = self._client.get_object(Bucket=self.bucket, Key=object_key)
            data = resp["Body"].read()
            ctype = resp.get("ContentType", "application/octet-stream")
            return data, ctype

        try:
            return await asyncio.to_thread(_fetch)
        except Exception as exc:
            raise ProblemError(
                status=404,
                title="Asset Not Found",
                detail=f"Could not retrieve ticket asset '{object_key}': {exc}",
            ) from exc
