from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[3] / "deploy" / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    dsn: str = Field(default="", validation_alias="ST_DSN")
    test_dsn: str = Field(default="", validation_alias="ST_TEST_DSN")
    etcd_endpoints_raw: str = Field(default="127.0.0.1:2379", validation_alias="ST_ETCD_ENDPOINTS")
    ingest_advertise: str = Field(default="127.0.0.1:8101", validation_alias="ST_INGEST_ADVERTISE")
    agent_advertise: str = Field(default="127.0.0.1:8102", validation_alias="ST_AGENT_ADVERTISE")
    tushare_token: str = Field(default="", validation_alias="TUSHARE_TOKEN")
    internal_secret: str = Field(default="", validation_alias="ST_INTERNAL_SECRET")
    smtp_host: str = Field(default="", validation_alias="ST_SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="ST_SMTP_PORT")
    smtp_username: str = Field(default="", validation_alias="ST_SMTP_USERNAME")
    smtp_password: str = Field(default="", validation_alias="ST_SMTP_PASSWORD", repr=False)
    smtp_from: str = Field(default="", validation_alias="ST_SMTP_FROM")
    public_url: str = Field(default="", validation_alias="ST_PUBLIC_URL")

    @property
    def mail_available(self) -> bool:
        return bool(self.smtp_host and self.smtp_from and self.public_url)
    ingest_fetch_concurrency: int = Field(
        default=2, validation_alias="ST_INGEST_FETCH_CONCURRENCY"
    )

    @property
    def etcd_endpoints(self) -> list[str]:
        return [e.strip() for e in self.etcd_endpoints_raw.split(",") if e.strip()]


settings = Settings()
