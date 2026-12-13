"""Supabase OAuth 2.0 (PKCE) authorization and encrypted token persistence."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol
from urllib.parse import urlencode, urlsplit

SUPABASE_AUTHORIZE_URL = "https://api.supabase.com/v1/oauth/authorize"
SUPABASE_TOKEN_URL = "https://api.supabase.com/v1/oauth/token"
SUPABASE_PROJECTS_URL = "https://api.supabase.com/v1/projects"


class SupabaseAuthError(RuntimeError):
    """Sanitized OAuth/Secrets error without leaking tokens or client secrets."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or f"Supabase auth failed: {code}")


@dataclass(frozen=True)
class SupabaseOAuthConfig:
    """Configuration for a Supabase OAuth App."""

    client_id: str
    client_secret: str
    redirect_uri: str


class HttpClient(Protocol):
    """Minimal HTTP transport protocol for testability without real network calls."""

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        timeout_seconds: float = 10.0,
    ) -> tuple[int, str]:
        ...


class OAuthStateStore(Protocol):
    """Workspace-scoped storage for pending OAuth state and PKCE verifier."""

    def create_pending(self, workspace: str, state: str, code_verifier: str) -> None:
        ...

    def consume_pending(self, workspace: str, state: str) -> str:
        ...


class TokenSecretStore(Protocol):
    """Encrypted storage for OAuth access/refresh tokens."""

    def store_tokens(
        self,
        workspace: str,
        connection_id: str,
        secret_payload: Mapping[str, Any],
    ) -> str:
        ...

    def get_tokens(self, workspace: str, connection_id: str) -> Mapping[str, Any]:
        ...


class InMemoryOAuthStateStore:
    """Ephemeral OAuth state store for local runs and unit tests."""

    def __init__(self) -> None:
        self._pending: dict[tuple[str, str], str] = {}

    def create_pending(self, workspace: str, state: str, code_verifier: str) -> None:
        self._pending[(workspace, state)] = code_verifier

    def consume_pending(self, workspace: str, state: str) -> str:
        key = (workspace, state)
        if key not in self._pending:
            raise SupabaseAuthError("invalid_state", "Invalid or expired OAuth state")
        return self._pending.pop(key)


class InMemoryTokenSecretStore:
    """Ephemeral token store for local runs and unit tests."""

    def __init__(self) -> None:
        self._secrets: dict[tuple[str, str], dict[str, Any]] = {}

    def store_tokens(
        self,
        workspace: str,
        connection_id: str,
        secret_payload: Mapping[str, Any],
    ) -> str:
        self._secrets[(workspace, connection_id)] = dict(secret_payload)
        return f"memory://{workspace}/{connection_id}"

    def get_tokens(self, workspace: str, connection_id: str) -> Mapping[str, Any]:
        key = (workspace, connection_id)
        if key not in self._secrets:
            raise SupabaseAuthError("unauthorized", "Supabase tokens not found")
        return dict(self._secrets[key])


class SecretsManagerTokenStore:
    """AWS Secrets Manager adapter for storing encrypted Supabase OAuth tokens."""

    def __init__(self, client: Any, *, prefix: str = "claudios/supabase/") -> None:
        if not prefix:
            raise ValueError("prefix must be non-empty")
        self._client = client
        self._prefix = prefix

    def _secret_name(self, workspace: str, connection_id: str) -> str:
        return f"{self._prefix}{workspace}/{connection_id}"

    def store_tokens(
        self,
        workspace: str,
        connection_id: str,
        secret_payload: Mapping[str, Any],
    ) -> str:
        name = self._secret_name(workspace, connection_id)
        secret_string = json.dumps(dict(secret_payload), separators=(",", ":"))
        try:
            response = self._client.put_secret_value(
                SecretId=name,
                SecretString=secret_string,
            )
            return str(response.get("ARN") or name)
        except Exception as exc:
            error_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if error_code != "ResourceNotFoundException":
                raise RuntimeError("Secrets Manager write failed") from None
        try:
            response = self._client.create_secret(
                Name=name,
                SecretString=secret_string,
                Description="Encrypted OAuth tokens for Claudios Supabase connection",
            )
            return str(response.get("ARN") or name)
        except Exception:
            raise RuntimeError("Secrets Manager create failed") from None

    def get_tokens(self, workspace: str, connection_id: str) -> Mapping[str, Any]:
        name = self._secret_name(workspace, connection_id)
        try:
            response = self._client.get_secret_value(SecretId=name)
        except Exception:
            raise RuntimeError("Secrets Manager read failed") from None
        raw = response.get("SecretString")
        if not isinstance(raw, str) or not raw:
            raise RuntimeError("Secrets Manager returned empty secret")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("Secrets Manager returned invalid JSON secret") from None
        if not isinstance(parsed, dict):
            raise RuntimeError("Secrets Manager returned invalid secret payload")
        return parsed


def _validate_config(config: SupabaseOAuthConfig) -> None:
    if not config.client_id or not config.client_secret:
        raise ValueError("Supabase OAuth client_id and client_secret are required")
    parsed = urlsplit(config.redirect_uri)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError("Supabase OAuth redirect_uri must be a clean HTTPS URL")


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _utc_iso(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def start_connect(
    *,
    workspace: str,
    config: SupabaseOAuthConfig,
    state_store: OAuthStateStore,
) -> dict[str, str]:
    """Build a Supabase OAuth authorization URL with PKCE S256 (no deprecated scope param)."""
    if not workspace:
        raise ValueError("authenticated workspace is required")
    _validate_config(config)
    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(48)
    state_store.create_pending(workspace, state, code_verifier)
    params = urlencode({
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "state": state,
        "code_challenge": _pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
    })
    return {"kind": "oauth", "url": f"{SUPABASE_AUTHORIZE_URL}?{params}"}


def _basic_auth_header(client_id: str, client_secret: str) -> str:
    token = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _exchange_code(
    *,
    code: str,
    code_verifier: str,
    config: SupabaseOAuthConfig,
    http_client: HttpClient,
) -> dict[str, Any]:
    try:
        status, body = http_client.request(
            "POST",
            SUPABASE_TOKEN_URL,
            headers={
                "Authorization": _basic_auth_header(config.client_id, config.client_secret),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": config.redirect_uri,
                "code_verifier": code_verifier,
            },
        )
    except Exception:
        raise SupabaseAuthError("unavailable", "Supabase token endpoint unreachable") from None

    if status in (400, 401):
        raise SupabaseAuthError("token_exchange_failed", "Supabase rejected authorization code")
    if status == 403:
        raise SupabaseAuthError("forbidden", "Supabase denied OAuth access")
    if status != 200:
        raise SupabaseAuthError("unavailable", f"Supabase token exchange returned HTTP {status}")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise SupabaseAuthError("unavailable", "Supabase token response was not valid JSON") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str) or not payload["access_token"]:
        raise SupabaseAuthError("token_exchange_failed", "Supabase token response missing access_token")
    return payload


def _fetch_projects(access_token: str, http_client: HttpClient) -> list[dict[str, Any]]:
    try:
        status, body = http_client.request(
            "GET",
            SUPABASE_PROJECTS_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except Exception:
        raise SupabaseAuthError("unavailable", "Supabase projects endpoint unreachable") from None

    if status == 401:
        raise SupabaseAuthError("unauthorized", "Supabase access token rejected")
    if status == 403:
        raise SupabaseAuthError("forbidden", "Missing projects:read permission")
    if status != 200:
        raise SupabaseAuthError("unavailable", f"Supabase projects returned HTTP {status}")

    try:
        projects = json.loads(body)
    except json.JSONDecodeError:
        raise SupabaseAuthError("unavailable", "Supabase projects response was not valid JSON") from None
    if not isinstance(projects, list) or not projects:
        raise SupabaseAuthError("no_projects", "No accessible Supabase projects granted")
    return projects


def _pick_project(projects: list[dict[str, Any]], project_ref: str | None) -> tuple[str, str]:
    if project_ref is not None:
        for proj in projects:
            ref = proj.get("id") or proj.get("ref")
            if ref == project_ref:
                return str(ref), str(proj.get("name") or ref)
        raise SupabaseAuthError("no_projects", "Requested Supabase project was not granted")
    first = projects[0]
    ref = first.get("id") or first.get("ref")
    if not isinstance(ref, str) or not ref:
        raise SupabaseAuthError("unavailable", "Supabase project entry missing ref/id")
    return ref, str(first.get("name") or ref)


def handle_callback(
    *,
    workspace: str,
    code: str,
    state: str,
    config: SupabaseOAuthConfig,
    state_store: OAuthStateStore,
    secret_store: TokenSecretStore,
    http_client: HttpClient,
    connection_id: str,
    project_ref: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Complete OAuth callback, encrypt tokens in secret_store, and return Connection."""
    if not workspace or not connection_id:
        raise ValueError("authenticated workspace and connection_id are required")
    if not isinstance(code, str) or not code or not isinstance(state, str) or not state:
        raise ValueError("OAuth code and state are required")
    _validate_config(config)

    code_verifier = state_store.consume_pending(workspace, state)
    tokens = _exchange_code(
        code=code,
        code_verifier=code_verifier,
        config=config,
        http_client=http_client,
    )
    projects = _fetch_projects(tokens["access_token"], http_client)
    selected_ref, project_name = _pick_project(projects, project_ref)

    secret_store.store_tokens(
        workspace,
        connection_id,
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token"),
            "expires_in": tokens.get("expires_in"),
            "token_type": tokens.get("token_type", "Bearer"),
            "project_ref": selected_ref,
        },
    )

    return {
        "id": connection_id,
        "provider": "supabase",
        "name": project_name,
        "externalAccountId": selected_ref,
        "status": "connected",
        "lastSyncAt": _utc_iso(now),
    }
