from __future__ import annotations

import base64
import hashlib
import html
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from seatall_mcp.auth.passwords import verify_password
from seatall_mcp.config import Settings
from seatall_mcp.db.database import Database
from seatall_mcp.models.schemas import CurrentIdentity


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime) -> str:
    return value.isoformat()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def append_query(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    current = parse_qs(parts.query, keep_blank_values=True)
    for key, value in params.items():
        current[key] = [value]
    query = urlencode([(key, item) for key, values in current.items() for item in values])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


class DemoOAuthError(ValueError):
    pass


class DemoOAuthService:
    """Small OAuth 2.1 authorization server for the capstone demo.

    It implements DCR, authorization-code + PKCE, and opaque bearer tokens. It is intentionally
    limited to the seeded SeatAll users and should be replaced by a managed identity provider
    before production use.
    """

    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings

    def register_client(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """Register a public OAuth client using RFC 7591 semantics.

        ChatGPT sends its desired client metadata to this endpoint. RFC 7591 requires the
        registration response to return the registered metadata, not only the generated
        client_id. We therefore preserve supported metadata and explicitly normalize the
        values this demo authorization server can honor.
        """
        if not isinstance(metadata, dict):
            raise DemoOAuthError("The registration body must be a JSON object")

        redirect_uris = metadata.get("redirect_uris")
        if not isinstance(redirect_uris, list) or not redirect_uris:
            raise DemoOAuthError("redirect_uris is required")
        cleaned = [self._validate_redirect_uri(str(uri)) for uri in redirect_uris]

        token_method = metadata.get("token_endpoint_auth_method", "none")
        if token_method != "none":
            raise DemoOAuthError(
                "Only public clients with token_endpoint_auth_method=none are supported"
            )

        requested_grants = metadata.get("grant_types", ["authorization_code"])
        if not isinstance(requested_grants, list) or "authorization_code" not in requested_grants:
            raise DemoOAuthError("grant_types must include authorization_code")

        requested_responses = metadata.get("response_types", ["code"])
        if not isinstance(requested_responses, list) or "code" not in requested_responses:
            raise DemoOAuthError("response_types must include code")

        requested_scope = metadata.get("scope")
        if requested_scope is not None and not isinstance(requested_scope, str):
            raise DemoOAuthError("scope must be a space-separated string")
        supported_scopes = set(self.settings.jwt_required_scopes)
        if requested_scope:
            requested_scopes = set(requested_scope.split())
            if not requested_scopes.issubset(supported_scopes):
                raise DemoOAuthError("One or more requested scopes are not supported")
            registered_scope = " ".join(sorted(requested_scopes))
        else:
            registered_scope = " ".join(self.settings.jwt_required_scopes)

        client_id = f"seatall_client_{secrets.token_urlsafe(18)}"
        issued_at = int(utc_now().timestamp())

        # RFC 7591 requires the successful response to contain all registered client metadata.
        # Retain extension metadata that ChatGPT may send, while overriding security-sensitive
        # and capability fields with values this authorization server actually supports.
        registered: dict[str, Any] = {
            key: value
            for key, value in metadata.items()
            if key
            not in {
                "client_id",
                "client_secret",
                "client_id_issued_at",
                "client_secret_expires_at",
                "registration_access_token",
                "registration_client_uri",
            }
        }
        registered.update(
            {
                "client_id": client_id,
                "client_id_issued_at": issued_at,
                "client_name": str(metadata.get("client_name") or "MCP Client")[:200],
                "redirect_uris": cleaned,
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code"],
                "response_types": ["code"],
                "scope": registered_scope,
            }
        )

        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO oauth_clients(
                    client_id, client_name, redirect_uris_json, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    client_id,
                    registered["client_name"],
                    json.dumps(cleaned),
                    json.dumps(registered),
                    iso(utc_now()),
                ),
            )
        return registered

    def create_login_request(self, params: dict[str, str]) -> dict[str, Any]:
        if params.get("response_type") != "code":
            raise DemoOAuthError("response_type must be code")
        client_id = params.get("client_id", "")
        redirect_uri = params.get("redirect_uri", "")
        code_challenge = params.get("code_challenge", "")
        if params.get("code_challenge_method") != "S256" or not code_challenge:
            raise DemoOAuthError("PKCE with code_challenge_method=S256 is required")
        resource = params.get("resource", "")
        if resource != self.settings.mcp_public_url:
            raise DemoOAuthError("resource must match the SeatAll MCP URL")

        client = self._get_client(client_id)
        if redirect_uri not in json.loads(client["redirect_uris_json"]):
            raise DemoOAuthError("redirect_uri is not registered for this client")

        requested_scopes = set((params.get("scope") or "").split())
        supported = set(self.settings.jwt_required_scopes)
        if not requested_scopes:
            requested_scopes = supported
        if not requested_scopes.issubset(supported):
            raise DemoOAuthError("One or more requested scopes are not supported")

        request_id = f"login_{secrets.token_urlsafe(24)}"
        expires = utc_now() + timedelta(seconds=self.settings.demo_login_request_ttl_seconds)
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO oauth_login_requests(
                    request_id, client_id, redirect_uri, scope, state, code_challenge,
                    resource, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    client_id,
                    redirect_uri,
                    " ".join(sorted(requested_scopes)),
                    params.get("state"),
                    code_challenge,
                    resource,
                    iso(expires),
                ),
            )
        return {**self.get_login_request(request_id), "client_name": client["client_name"]}

    def get_login_request(self, request_id: str) -> dict[str, Any]:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM oauth_login_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if not row:
                raise DemoOAuthError("Login request was not found")
            data = dict(row)
            if data["used_at"]:
                raise DemoOAuthError("Login request has already been used")
            if datetime.fromisoformat(data["expires_at"]) <= utc_now():
                raise DemoOAuthError("Login request has expired")
            return data

    def list_login_users(self) -> list[dict[str, str]]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT user_id, display_name, email FROM users "
                "WHERE member_type = 'seatall_member' ORDER BY user_id"
            ).fetchall()
            return [dict(row) for row in rows]

    def authenticate_and_issue_code(self, request_id: str, login: str, password: str) -> str:
        request_data = self.get_login_request(request_id)
        with self.database.transaction() as connection:
            user = connection.execute(
                "SELECT * FROM users WHERE user_id = ? OR email = ? COLLATE NOCASE",
                (login.strip(), login.strip().lower()),
            ).fetchone()
            if not user or not verify_password(
                password, user["password_salt"], user["password_hash"]
            ):
                raise DemoOAuthError("Invalid SeatAll user ID/email or password")
            if user["member_type"] != "seatall_member":
                raise DemoOAuthError("Guest accounts cannot connect to SeatAll MCP")

            raw_code = secrets.token_urlsafe(36)
            expires = utc_now() + timedelta(
                seconds=self.settings.demo_authorization_code_ttl_seconds
            )
            connection.execute(
                """
                INSERT INTO oauth_authorization_codes(
                    code_hash, client_id, user_id, redirect_uri, scope, code_challenge,
                    resource, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest(raw_code),
                    request_data["client_id"],
                    user["user_id"],
                    request_data["redirect_uri"],
                    request_data["scope"],
                    request_data["code_challenge"],
                    request_data["resource"],
                    iso(expires),
                ),
            )
            connection.execute(
                "UPDATE oauth_login_requests SET used_at = ? WHERE request_id = ?",
                (iso(utc_now()), request_id),
            )

        params = {"code": raw_code}
        if request_data["state"]:
            params["state"] = request_data["state"]
        return append_query(request_data["redirect_uri"], params)

    def exchange_code(
        self,
        *,
        code: str,
        client_id: str,
        redirect_uri: str,
        code_verifier: str,
        resource: str,
    ) -> dict[str, Any]:
        if resource != self.settings.mcp_public_url:
            raise DemoOAuthError("resource must match the SeatAll MCP URL")
        code_hash = digest(code)
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM oauth_authorization_codes WHERE code_hash = ?", (code_hash,)
            ).fetchone()
            if not row:
                raise DemoOAuthError("Authorization code is invalid")
            data = dict(row)
            if data["used_at"]:
                raise DemoOAuthError("Authorization code has already been used")
            if datetime.fromisoformat(data["expires_at"]) <= utc_now():
                raise DemoOAuthError("Authorization code has expired")
            if data["client_id"] != client_id or data["redirect_uri"] != redirect_uri:
                raise DemoOAuthError("Authorization code does not match this client")
            if data["resource"] != resource:
                raise DemoOAuthError("Authorization code does not match this resource")
            if not self._pkce_matches(code_verifier, data["code_challenge"]):
                raise DemoOAuthError("PKCE verification failed")

            raw_token = secrets.token_urlsafe(48)
            expires = utc_now() + timedelta(seconds=self.settings.demo_access_token_ttl_seconds)
            connection.execute(
                """
                INSERT INTO oauth_access_tokens(
                    token_hash, client_id, user_id, scope, resource, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest(raw_token),
                    client_id,
                    data["user_id"],
                    data["scope"],
                    resource,
                    iso(expires),
                    iso(utc_now()),
                ),
            )
            connection.execute(
                "UPDATE oauth_authorization_codes SET used_at = ? WHERE code_hash = ?",
                (iso(utc_now()), code_hash),
            )

        return {
            "access_token": raw_token,
            "token_type": "Bearer",
            "expires_in": self.settings.demo_access_token_ttl_seconds,
            "scope": data["scope"],
        }

    def verify_access_token(self, raw_token: str) -> CurrentIdentity:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT t.*, u.email, u.display_name
                FROM oauth_access_tokens t
                JOIN users u ON u.user_id = t.user_id
                WHERE t.token_hash = ?
                """,
                (digest(raw_token),),
            ).fetchone()
            if not row:
                raise DemoOAuthError("The access token is invalid")
            data = dict(row)
            if data["revoked_at"] or datetime.fromisoformat(data["expires_at"]) <= utc_now():
                raise DemoOAuthError("The access token is expired or revoked")
            if data["resource"] != self.settings.mcp_public_url:
                raise DemoOAuthError("The access token is not intended for this MCP server")
            return CurrentIdentity(
                subject=f"demo:{data['user_id']}",
                email=data["email"],
                display_name=data["display_name"],
                scopes=frozenset(data["scope"].split()),
            )

    def _get_client(self, client_id: str) -> dict[str, Any]:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM oauth_clients WHERE client_id = ?", (client_id,)
            ).fetchone()
            if not row:
                raise DemoOAuthError("OAuth client is not registered")
            return dict(row)

    @staticmethod
    def _validate_redirect_uri(uri: str) -> str:
        parts = urlsplit(uri)
        if parts.scheme == "https" and parts.netloc:
            return uri
        if parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}:
            return uri
        raise DemoOAuthError("Redirect URIs must use HTTPS or localhost HTTP")

    @staticmethod
    def _pkce_matches(code_verifier: str, expected_challenge: str) -> bool:
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        return secrets.compare_digest(challenge, expected_challenge)


def render_login_page(
    request_data: dict[str, Any], users: list[dict[str, str]], error: str | None = None
) -> str:
    options = "".join(
        f'<option value="{html.escape(user["user_id"])}">'
        f'{html.escape(user["display_name"] or user["user_id"])} '
        f'({html.escape(user["user_id"])})</option>'
        for user in users
    )
    error_html = (
        f'<div class="error">{html.escape(error)}</div>' if error else ""
    )
    client_name = html.escape(str(request_data.get("client_name") or "ChatGPT"))
    scope = html.escape(str(request_data.get("scope") or "seatall:read seatall:write"))
    request_id = html.escape(request_data["request_id"])
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Connect SeatAll</title>
  <style>
    body {{ font-family: Inter, system-ui, sans-serif; background:#f6f7f9; margin:0; color:#17202a; }}
    main {{ max-width:430px; margin:8vh auto; background:white; border-radius:18px; padding:32px;
            box-shadow:0 18px 55px rgba(20,30,50,.12); }}
    h1 {{ margin:0 0 8px; font-size:28px; }}
    p {{ color:#52606d; line-height:1.5; }}
    label {{ display:block; font-weight:650; margin:20px 0 7px; }}
    select,input {{ width:100%; box-sizing:border-box; padding:12px 13px; border:1px solid #cbd2d9;
                    border-radius:10px; font-size:16px; }}
    button {{ width:100%; margin-top:24px; padding:13px; border:0; border-radius:10px;
              font-size:16px; font-weight:700; cursor:pointer; background:#111827; color:white; }}
    .details {{ background:#f2f4f7; padding:12px; border-radius:10px; font-size:13px; }}
    .error {{ background:#fff0f0; color:#a61b1b; padding:11px; border-radius:9px; margin:14px 0; }}
    .note {{ font-size:12px; margin-top:16px; }}
  </style>
</head>
<body>
<main>
  <h1>Connect SeatAll</h1>
  <p><strong>{client_name}</strong> is requesting access to your SeatAll demo account.</p>
  <div class="details">Permissions: {scope}</div>
  {error_html}
  <form method="post" action="/oauth/authorize">
    <input type="hidden" name="request_id" value="{request_id}" />
    <label for="login">Demo user</label>
    <select id="login" name="login" required>{options}</select>
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required />
    <button type="submit">Sign in and connect</button>
  </form>
  <p class="note">Capstone demo only. Replace this local authorization server before production.</p>
</main>
</body>
</html>"""


async def read_urlencoded(request: Request) -> dict[str, str]:
    body = (await request.body()).decode("utf-8")
    parsed = parse_qs(body, keep_blank_values=True)
    return {key: values[-1] for key, values in parsed.items()}


def oauth_routes(service: DemoOAuthService, settings: Settings):
    async def metadata(_: Request) -> JSONResponse:
        base = settings.server_base_url
        return JSONResponse(
            {
                "issuer": base,
                "authorization_endpoint": f"{base}/oauth/authorize",
                "token_endpoint": f"{base}/oauth/token",
                "registration_endpoint": f"{base}/oauth/register",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code"],
                "token_endpoint_auth_methods_supported": ["none"],
                "code_challenge_methods_supported": ["S256"],
                "scopes_supported": settings.jwt_required_scopes,
            }
        )

    async def register(request: Request) -> JSONResponse:
        no_store_headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
        try:
            payload = await request.json()
            return JSONResponse(
                service.register_client(payload),
                status_code=201,
                headers=no_store_headers,
            )
        except json.JSONDecodeError as exc:
            return JSONResponse(
                {
                    "error": "invalid_client_metadata",
                    "error_description": f"Registration body is not valid JSON: {exc}",
                },
                status_code=400,
                headers=no_store_headers,
            )
        except DemoOAuthError as exc:
            description = str(exc)
            error = (
                "invalid_redirect_uri"
                if "redirect" in description.lower()
                else "invalid_client_metadata"
            )
            return JSONResponse(
                {"error": error, "error_description": description},
                status_code=400,
                headers=no_store_headers,
            )

    async def authorize(request: Request) -> Response:
        if request.method == "GET":
            try:
                params = {key: value for key, value in request.query_params.items()}
                login_request = service.create_login_request(params)
                return HTMLResponse(
                    render_login_page(login_request, service.list_login_users())
                )
            except DemoOAuthError as exc:
                return JSONResponse(
                    {"error": "invalid_request", "error_description": str(exc)}, status_code=400
                )

        form = await read_urlencoded(request)
        request_id = form.get("request_id", "")
        try:
            redirect_url = service.authenticate_and_issue_code(
                request_id, form.get("login", ""), form.get("password", "")
            )
            return RedirectResponse(redirect_url, status_code=302)
        except DemoOAuthError as exc:
            try:
                login_request = service.get_login_request(request_id)
                client = service._get_client(login_request["client_id"])
                login_request["client_name"] = client["client_name"]
                return HTMLResponse(
                    render_login_page(
                        login_request, service.list_login_users(), error=str(exc)
                    ),
                    status_code=401,
                )
            except DemoOAuthError:
                return JSONResponse(
                    {"error": "access_denied", "error_description": str(exc)}, status_code=401
                )

    async def token(request: Request) -> JSONResponse:
        form = await read_urlencoded(request)
        if form.get("grant_type") != "authorization_code":
            return JSONResponse(
                {
                    "error": "unsupported_grant_type",
                    "error_description": "Only authorization_code is supported",
                },
                status_code=400,
            )
        try:
            result = service.exchange_code(
                code=form.get("code", ""),
                client_id=form.get("client_id", ""),
                redirect_uri=form.get("redirect_uri", ""),
                code_verifier=form.get("code_verifier", ""),
                resource=form.get("resource", ""),
            )
            return JSONResponse(
                result,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )
        except DemoOAuthError as exc:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": str(exc)}, status_code=400
            )

    return metadata, register, authorize, token
