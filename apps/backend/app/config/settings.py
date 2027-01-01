import os
from typing import Any, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _clean_opt(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


class Settings(BaseSettings):
    """Centralized 12-Factor configuration for K3s, Docker Compose, and AWS."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Runtime mode
    BACKEND_MODE: Literal["api", "worker", "all"] = "all"
    BACKEND_PORT: int = 8000
    CORS_ALLOW_ORIGINS: str = "*"

    # v2 requires a separate operator credential. Local demos remain read/write.
    REQUIRE_OPERATOR: bool = False
    OPERATOR_TOKEN: str | None = None
    PILOT_TOKEN: str | None = None
    ARCHIVIST_TOKEN: str | None = None

    # MQTT
    MQTT_BROKER_HOST: str = "mqtt-broker"
    MQTT_BROKER_PORT: int = 1883
    MQTT_USERNAME: str | None = None
    MQTT_PASSWORD: str | None = None
    MQTT_TLS_ENABLED: bool = False
    MQTT_TLS_INSECURE: bool = False
    MQTT_CA_CERT_PATH: str | None = None
    MQTT_TOPIC_TELEMETRY: str = "$share/workers/uav/+/telemetry"
    MQTT_QOS_TELEMETRY: int = 1
    MQTT_TOPIC_STATUS: str = "$share/workers/uav/+/status"
    MQTT_QOS_STATUS: int = 1
    MQTT_TOPIC_SWARM_COMMANDS: str = "swarm/all/commands"

    # Swarm Coordinator & Collision Avoidance Guard
    COORDINATOR_ENABLED: bool = True
    COORDINATOR_INTERVAL_SEC: float = 0.5
    COORDINATOR_LOCK_KEY: str = "uav:coordinator:lock"
    COORDINATOR_LOCK_TTL_MS: int = 1500
    COLLISION_HORIZ_THRESHOLD_M: float = 50.0
    COLLISION_VERT_THRESHOLD_M: float = 15.0
    COLLISION_AVOID_DELTA_ALT_M: float = 15.0
    COLLISION_AVOID_DURATION_SEC: float = 8.0
    COLLISION_COOLDOWN_SEC: float = 10.0
    POD_ID: str | None = None

    # Redis
    REDIS_URL: str | None = None
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str | None = None
    REDIS_DB: int = 0
    REDIS_TLS: bool = False
    UAV_LATEST_TTL_SECONDS: int = 300
    UAV_FLEET_TTL_SECONDS: int = 300
    UAV_PATH_MAX_POINTS: int = 100

    # S3 / MinIO Object Storage
    S3_BUCKET: str | None = None
    S3_REGION: str = "us-east-1"
    S3_ENDPOINT_URL: str | None = None
    S3_ACCESS_KEY: str | None = None
    S3_SECRET_KEY: str | None = None
    S3_AUTO_CREATE_BUCKET: bool = False

    # Legacy MinIO fallbacks
    MINIO_ENDPOINT: str | None = None
    MINIO_ACCESS_KEY: str | None = None
    MINIO_SECRET_KEY: str | None = None
    MINIO_BUCKET: str | None = None
    MINIO_SECURE: bool = False

    # TimescaleDB / PostgreSQL Warm Storage
    TIMESCALEDB_ENABLED: bool = False
    DATABASE_URL: str | None = None
    POSTGRES_HOST: str = "timescaledb"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "uav"
    POSTGRES_PASSWORD: str = "demo-postgres-password-change-me"
    POSTGRES_DB: str = "telemetry"
    TIMESCALEDB_POOL_MIN_SIZE: int = 1
    TIMESCALEDB_POOL_MAX_SIZE: int = 5
    TIMESCALEDB_AUTO_INIT_SCHEMA: bool = True
    TIMESCALE_QUEUE_MAXSIZE: int = 10000
    TIMESCALE_BATCH_SIZE: int = 200
    TIMESCALE_FLUSH_INTERVAL_SEC: float = 0.5

    # Safety Corridor Config (Tam DHBK Q.10)
    SAFETY_CENTER_LAT: float = 10.7725
    SAFETY_CENTER_LON: float = 106.6578
    SAFETY_RADIUS_KM: float = 1.2

    @field_validator("BACKEND_PORT", "REDIS_PORT", "MQTT_BROKER_PORT", "POSTGRES_PORT", mode="before")
    @classmethod
    def _parse_k8s_service_port(cls, value: Any) -> Any:
        """Handle Kubernetes auto-injected '<SVC>_PORT=tcp://ip:port' env vars."""
        if isinstance(value, str) and value.startswith("tcp://"):
            return int(value.rsplit(":", 1)[-1])
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [item.strip() for item in self.CORS_ALLOW_ORIGINS.split(",") if item.strip()]
        return origins or ["*"]

    @property
    def effective_mqtt_username(self) -> str | None:
        return _clean_opt(self.MQTT_USERNAME)

    @property
    def effective_mqtt_password(self) -> str | None:
        return _clean_opt(self.MQTT_PASSWORD)

    @property
    def effective_mqtt_ca_cert_path(self) -> str | None:
        return _clean_opt(self.MQTT_CA_CERT_PATH)

    @property
    def effective_redis_url(self) -> str:
        explicit = _clean_opt(self.REDIS_URL)
        if explicit:
            return explicit
        scheme = "rediss" if self.REDIS_TLS else "redis"
        password = _clean_opt(self.REDIS_PASSWORD)
        auth = f":{password}@" if password else ""
        return f"{scheme}://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def effective_s3_bucket(self) -> str:
        return _clean_opt(self.S3_BUCKET) or _clean_opt(self.MINIO_BUCKET) or "uav-flight-logs"

    @property
    def effective_s3_endpoint_url(self) -> str | None:
        if self.S3_ENDPOINT_URL is not None:
            return _clean_opt(self.S3_ENDPOINT_URL)
        legacy = _clean_opt(self.MINIO_ENDPOINT)
        if legacy:
            if legacy.startswith(("http://", "https://")):
                return legacy
            scheme = "https" if self.MINIO_SECURE else "http"
            return f"{scheme}://{legacy}"
        return None

    @property
    def effective_s3_access_key(self) -> str | None:
        return _clean_opt(self.S3_ACCESS_KEY) or _clean_opt(self.MINIO_ACCESS_KEY)

    @property
    def effective_s3_secret_key(self) -> str | None:
        return _clean_opt(self.S3_SECRET_KEY) or _clean_opt(self.MINIO_SECRET_KEY)

    @property
    def effective_s3_auto_create_bucket(self) -> bool:
        if os.getenv("S3_AUTO_CREATE_BUCKET") is not None:
            return self.S3_AUTO_CREATE_BUCKET
        return self.effective_s3_endpoint_url is not None

    @property
    def effective_database_url(self) -> str:
        explicit = _clean_opt(self.DATABASE_URL)
        if explicit:
            return explicit
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


    @property
    def effective_pod_id(self) -> str:
        return _clean_opt(self.POD_ID) or os.getenv("HOSTNAME") or f"worker-{os.getpid()}"


settings = Settings()
