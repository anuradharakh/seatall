from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from seatall_mcp.auth.demo_oauth import DemoOAuthService
from seatall_mcp.config import Settings
from seatall_mcp.db.database import Database
from seatall_mcp.db.seed_data import seed_demo_data
from seatall_mcp.repositories.group_repository import GroupRepository
from seatall_mcp.repositories.user_repository import UserRepository


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_path=tmp_path / "demo.db",
        auth_mode="demo_oauth",
        mcp_public_url="http://localhost:8001/mcp",
        seatall_demo_password="SeatAll@123",
        reset_demo_password_on_start=True,
    )


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")


def test_seed_copies_api_user_ids_profiles_and_groups(tmp_path: Path):
    settings = make_settings(tmp_path)
    database = Database(settings.database_path)
    database.initialize()
    seed_demo_data(database, settings)

    users = UserRepository(database)
    groups = GroupRepository(database, users)

    anu = users.get_by_id("user_004")
    assert anu is not None
    assert anu["display_name"] == "Anu"
    assert anu["email"] == "anu@seatall.demo"
    assert anu["preferences"]["dietary"] == ["vegetarian"]
    assert anu["calendar"]["provider"] == "google"

    anu_groups = groups.list_for_user("user_004")
    assert {group["group_id"] for group in anu_groups} == {"seatall_team", "veg_friends"}
    seatall_team = next(group for group in anu_groups if group["group_id"] == "seatall_team")
    assert [member["user_id"] for member in seatall_team["members"]] == [
        "user_001",
        "user_002",
        "user_003",
        "user_004",
    ]


def test_demo_oauth_login_preserves_stable_user_id(tmp_path: Path):
    settings = make_settings(tmp_path)
    database = Database(settings.database_path)
    database.initialize()
    seed_demo_data(database, settings)
    oauth = DemoOAuthService(database, settings)

    client = oauth.register_client(
        {
            "client_name": "SeatAll Test Client",
            "redirect_uris": ["http://localhost:6274/oauth/callback"],
            "token_endpoint_auth_method": "none",
        }
    )
    verifier = "a-very-long-demo-code-verifier-with-more-than-forty-three-characters"
    login_request = oauth.create_login_request(
        {
            "response_type": "code",
            "client_id": client["client_id"],
            "redirect_uri": "http://localhost:6274/oauth/callback",
            "scope": "seatall:read seatall:write",
            "state": "test-state",
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
            "resource": settings.mcp_public_url,
        }
    )

    redirect = oauth.authenticate_and_issue_code(
        login_request["request_id"], "user_004", "SeatAll@123"
    )
    params = parse_qs(urlsplit(redirect).query)
    assert params["state"] == ["test-state"]

    token_response = oauth.exchange_code(
        code=params["code"][0],
        client_id=client["client_id"],
        redirect_uri="http://localhost:6274/oauth/callback",
        code_verifier=verifier,
        resource=settings.mcp_public_url,
    )
    identity = oauth.verify_access_token(token_response["access_token"])
    assert identity.subject == "demo:user_004"
    assert str(identity.email) == "anu@seatall.demo"
    assert identity.display_name == "Anu"


def test_dcr_response_returns_all_registered_metadata(tmp_path: Path):
    settings = make_settings(tmp_path)
    database = Database(settings.database_path)
    database.initialize()
    seed_demo_data(database, settings)
    oauth = DemoOAuthService(database, settings)

    registered = oauth.register_client(
        {
            "client_name": "ChatGPT SeatAll Connector",
            "client_uri": "https://chatgpt.com",
            "redirect_uris": ["https://chatgpt.com/connector/oauth/example"],
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "seatall:read seatall:write",
            "example_extension": "preserved",
        }
    )

    assert registered["client_id"].startswith("seatall_client_")
    assert isinstance(registered["client_id_issued_at"], int)
    assert registered["redirect_uris"] == [
        "https://chatgpt.com/connector/oauth/example"
    ]
    assert registered["grant_types"] == ["authorization_code"]
    assert registered["response_types"] == ["code"]
    assert registered["token_endpoint_auth_method"] == "none"
    assert registered["scope"] == "seatall:read seatall:write"
    assert registered["client_uri"] == "https://chatgpt.com"
    assert registered["example_extension"] == "preserved"

    with database.connect() as connection:
        row = connection.execute(
            "SELECT metadata_json FROM oauth_clients WHERE client_id = ?",
            (registered["client_id"],),
        ).fetchone()
    assert row is not None
    assert "example_extension" in row["metadata_json"]
