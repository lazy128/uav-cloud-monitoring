import json
import logging
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from ...config.settings import settings

logger = logging.getLogger(__name__)


class S3Storage:
    """S3-compatible object storage adapter supporting both MinIO and AWS S3 IAM Roles."""

    def __init__(self) -> None:
        self.client = None
        self._bucket_verified = False
        self._init_client()

    def _init_client(self) -> None:
        try:
            endpoint_url = settings.effective_s3_endpoint_url
            access_key = settings.effective_s3_access_key
            secret_key = settings.effective_s3_secret_key

            s3_cfg: dict[str, Any] = {"signature_version": "s3v4"}
            if endpoint_url:
                s3_cfg["s3"] = {"addressing_style": "path"}

            kwargs: dict[str, Any] = {
                "service_name": "s3",
                "region_name": settings.S3_REGION,
                "config": BotoConfig(**s3_cfg),
            }
            if endpoint_url:
                kwargs["endpoint_url"] = endpoint_url
            if access_key and secret_key:
                kwargs["aws_access_key_id"] = access_key
                kwargs["aws_secret_access_key"] = secret_key

            self.client = boto3.client(**kwargs)
            self._bucket_verified = False
        except Exception:
            self.client = None
            self._bucket_verified = False
            logger.warning("Could not initialize S3 client; will retry on request.", exc_info=True)

    def _ensure_bucket(self) -> None:
        if self.client is None:
            self._init_client()
        if self.client is None:
            raise RuntimeError("S3 client is not initialized")

        if self._bucket_verified or not settings.effective_s3_auto_create_bucket:
            return

        bucket = settings.effective_s3_bucket
        try:
            self.client.head_bucket(Bucket=bucket)
            self._bucket_verified = True
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchBucket", "NotFound"} or status == 404:
                try:
                    if settings.S3_REGION == "us-east-1":
                        self.client.create_bucket(Bucket=bucket)
                    else:
                        self.client.create_bucket(
                            Bucket=bucket,
                            CreateBucketConfiguration={"LocationConstraint": settings.S3_REGION},
                        )
                except ClientError as create_exc:
                    create_code = str(create_exc.response.get("Error", {}).get("Code", ""))
                    if create_code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                        raise
                self._bucket_verified = True
            else:
                raise

    def health_check(self) -> bool:
        try:
            self._init_client()
            return self.client is not None
        except Exception:
            return False

    def save_flight_log(self, uav_id: str, path_data: list) -> str:
        self._ensure_bucket()
        now = datetime.now(timezone.utc)
        object_name = f"{uav_id}_{now.strftime('%Y%m%d_%H%M%S')}.json"
        payload = {
            "uav_id": uav_id,
            "archived_at": now.isoformat(),
            "total_points": len(path_data),
            "points": path_data,
        }
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.client.put_object(
            Bucket=settings.effective_s3_bucket,
            Key=object_name,
            Body=data,
            ContentType="application/json",
        )
        return object_name

    def list_flight_logs(self) -> list[dict[str, Any]]:
        self._ensure_bucket()
        paginator = self.client.get_paginator("list_objects_v2")
        logs: list[dict[str, Any]] = []
        for page in paginator.paginate(Bucket=settings.effective_s3_bucket):
            for obj in page.get("Contents", []):
                last_mod = obj.get("LastModified")
                logs.append(
                    {
                        "filename": obj["Key"],
                        "size_bytes": obj["Size"],
                        "last_modified": last_mod.isoformat() if last_mod else None,
                    }
                )
        return sorted(
            logs,
            key=lambda item: datetime.fromisoformat(item["last_modified"]).timestamp()
            if item["last_modified"]
            else float("-inf"),
            reverse=True,
        )

    def get_flight_log(self, object_name: str) -> dict[str, Any]:
        if not object_name or "/" in object_name or "\\" in object_name or ".." in object_name:
            raise FileNotFoundError(object_name)
        self._ensure_bucket()
        body = None
        try:
            response = self.client.get_object(
                Bucket=settings.effective_s3_bucket,
                Key=object_name,
            )
            body = response["Body"]
            return json.loads(body.read().decode("utf-8"))
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"NoSuchKey", "NoSuchObject", "404", "NotFound"} or status == 404:
                raise FileNotFoundError(object_name) from exc
            raise
        finally:
            if body is not None:
                body.close()


    def upload_json(self, filename: str, data: dict[str, Any]) -> str:
        self._ensure_bucket()
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.client.put_object(
            Bucket=settings.effective_s3_bucket,
            Key=filename,
            Body=encoded,
            ContentType="application/json",
        )
        return filename

    def list_files(self) -> list[dict[str, Any]]:
        return self.list_flight_logs()

    def get_json(self, filename: str) -> dict[str, Any]:
        return self.get_flight_log(filename)


storage = S3Storage()
