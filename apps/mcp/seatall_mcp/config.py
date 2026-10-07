from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8001
    mcp_public_url: str = "http://localhost:8001/mcp"
    mcp_allowed_hosts: list[str] = Field(default_factory=lambda: ["localhost", "127.0.0.1"])
    database_path: Path = Path("./data/seatall_mcp.db")

    # demo_oauth gives ChatGPT/MCP Inspector a real browser login flow.
    # dev keeps the request-header shortcut for quick local testing.
    # jwt is available when SeatAll later uses an external identity provider.
    auth_mode: Literal["demo_oauth", "dev", "jwt"] = "demo_oauth"
    seatall_dev_user_email: str = "anu@seatall.demo"

    seed_demo_data: bool = True
    reset_demo_password_on_start: bool = True
    seatall_demo_password: str = "SeatAll@123"
    seatall_user_001_email: str = "alberto@seatall.demo"
    seatall_user_002_email: str = "beste@seatall.demo"
    seatall_user_003_email: str = "minhae@seatall.demo"
    seatall_user_004_email: str = "anu@seatall.demo"
    seatall_guest_001_email: str = "guest@seatall.demo"
    demo_access_token_ttl_seconds: int = 8 * 60 * 60
    demo_authorization_code_ttl_seconds: int = 5 * 60
    demo_login_request_ttl_seconds: int = 10 * 60

    authorization_server_url: str | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwt_jwks_url: str | None = None
    jwt_email_claims: list[str] = Field(
        default_factory=lambda: ["email", "preferred_username", "upn"]
    )
    jwt_required_scopes: list[str] = Field(
        default_factory=lambda: ["seatall:read", "seatall:write"]
    )

    @field_validator("mcp_allowed_hosts", "jwt_email_claims", "jwt_required_scopes", mode="before")
    @classmethod
    def split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @property
    def server_base_url(self) -> str:
        if self.authorization_server_url:
            return self.authorization_server_url.rstrip("/")
        public = self.mcp_public_url.rstrip("/")
        return public[:-4] if public.endswith("/mcp") else public

    @property
    def demo_email_by_user_id(self) -> dict[str, str]:
        return {
            "user_001": self.seatall_user_001_email.lower().strip(),
            "user_002": self.seatall_user_002_email.lower().strip(),
            "user_003": self.seatall_user_003_email.lower().strip(),
            "user_004": self.seatall_user_004_email.lower().strip(),
            "guest_001": self.seatall_guest_001_email.lower().strip(),
        }

    def validate_auth_configuration(self) -> None:
        if self.auth_mode != "jwt":
            return
        missing = [
            name
            for name, value in {
                "AUTHORIZATION_SERVER_URL": self.authorization_server_url,
                "JWT_ISSUER": self.jwt_issuer,
                "JWT_AUDIENCE": self.jwt_audience,
                "JWT_JWKS_URL": self.jwt_jwks_url,
            }.items()
            if not value
        ]
        if missing:
            raise ValueError(f"Missing JWT settings: {', '.join(missing)}")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_auth_configuration()
    return settings
