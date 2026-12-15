"""Google OAuth 2.0 (PKCE + offline access) and encrypted token store for Firebase."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import secrets
from typing import Any, Callable, Mapping, Protocol, Sequence
from urllib.parse import urlencode, urlsplit

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
FIREBASE_PROJECTS_URL = "https://firebase.googleapis.com/v1beta1/projects"
REQUIRED_GOOGLE_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/firebase.readonly",
    "https://www.googleapis.com/auth/monitoring.read",
    "https://www.googleapis.com/auth/logging.read",
)


class FirebaseAuthError(RuntimeError):
    """Sanitized Google/Firebase OAuth error without leaking tokens or secrets."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or f"Firebase auth failed: {code}")


@dataclass(frozen=True)
class GoogleOAuthConfig:
    """Configuration for a Google OAuth 2.0 Web Client used with Firebase."""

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
        json_body: Mapping[str, Any] | None = None,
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
    """Ephemeral OAuth state store for local tests and single-process runs only.

    Do NOT use across deployed Lambda instances or cold starts; use DynamoDBOAuthStateStore.
    """

    def __init__(self) -> None:
        self._pending: dict[tuple[str, str], str] = {}

    def create_pending(self, workspace: str, state: str, code_verifier: str) -> None:
        self._pending[(workspace, state)] = code_verifier

    def consume_pending(self, workspace: str, state: str) -> str:
        key = (workspace, state)
        if key not in self._pending:
            raise FirebaseAuthError("invalid_state", "Invalid or expired OAuth state")
        return self._pending.pop(key)


class DynamoDBOAuthStateStore:
    """Shared DynamoDB OAuth/PKCE state store with TTL and atomic single-use consume."""

    def __init__(
        self,
        client: Any,
        table_name: str,
        *,
        pk_attr: str = "pk",
        ttl_attr: str = "ttl",
        ttl_seconds: int = 600,
        key_prefix: str = "oauth#firebase#",
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        if not table_name or not pk_attr or not ttl_attr or not key_prefix:
            raise ValueError("table_name, pk_attr, ttl_attr and key_prefix are required")
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds < 60:
            raise ValueError("ttl_seconds must be an integer >= 60")
        self._client = client
        self._table_name = table_name
        self._pk_attr = pk_attr
        self._ttl_attr = ttl_attr
        self._ttl_seconds = ttl_seconds
        self._key_prefix = key_prefix
        self._now_fn = now_fn

    def _item_key(self, workspace: str, state: str) -> str:
        return f"{self._key_prefix}{workspace}#{state}"

    def _now_epoch(self) -> int:
        moment = self._now_fn() if self._now_fn is not None else datetime.now(timezone.utc)
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("now_fn must return a timezone-aware datetime")
        return int(moment.astimezone(timezone.utc).timestamp())

    def create_pending(self, workspace: str, state: str, code_verifier: str) -> None:
        expires_at = self._now_epoch() + self._ttl_seconds
        try:
            self._client.put_item(
                TableName=self._table_name,
                Item={
                    self._pk_attr: {"S": self._item_key(workspace, state)},
                    "code_verifier": {"S": code_verifier},
                    self._ttl_attr: {"N": str(expires_at)},
                },
                ConditionExpression="attribute_not_exists(#pk)",
                ExpressionAttributeNames={"#pk": self._pk_attr},
            )
        except Exception:
            raise RuntimeError("DynamoDB OAuth state write failed") from None

    def consume_pending(self, workspace: str, state: str) -> str:
        now_epoch = self._now_epoch()
        try:
            response = self._client.delete_item(
                TableName=self._table_name,
                Key={self._pk_attr: {"S": self._item_key(workspace, state)}},
                ConditionExpression="attribute_exists(#pk) AND #ttl > :now",
                ExpressionAttributeNames={"#pk": self._pk_attr, "#ttl": self._ttl_attr},
                ExpressionAttributeValues={":now": {"N": str(now_epoch)}},
                ReturnValues="ALL_OLD",
            )
        except Exception as exc:
            error_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if error_code == "ConditionalCheckFailedException":
                raise FirebaseAuthError("invalid_state", "Invalid or expired OAuth state") from None
            raise RuntimeError("DynamoDB OAuth state consume failed") from None

        attrs = response.get("Attributes") or {}
        verifier = attrs.get("code_verifier", {}).get("S")
        if not isinstance(verifier, str) or not verifier:
            raise FirebaseAuthError("invalid_state", "Invalid or expired OAuth state")
        return verifier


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
            raise FirebaseAuthError("token_expired", "Firebase tokens not found")
        return dict(self._secrets[key])


class SecretsManagerTokenStore:
    """AWS Secrets Manager adapter for storing encrypted Firebase OAuth tokens."""

    def __init__(self, client: Any, *, prefix: str = "claudios/firebase/") -> None:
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
                Description="Encrypted OAuth tokens for Claudios Firebase connection",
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


def _validate_config(config: GoogleOAuthConfig) -> None:
    if not config.client_id or not config.client_secret:
        raise ValueError("Google OAuth client_id and client_secret are required")
    parsed = urlsplit(config.redirect_uri)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError("Google OAuth redirect_uri must be a clean HTTPS URL")


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _utc_iso(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def start_connect(
    *,
    workspace: str,
    config: GoogleOAuthConfig,
    state_store: OAuthStateStore,
) -> dict[str, str]:
    """Build a Google OAuth 2.0 URL with PKCE S256 and read-only Firebase/GCP scopes."""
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
        "scope": " ".join(REQUIRED_GOOGLE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
        "state": state,
        "code_challenge": _pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
    })
    return {"kind": "oauth", "url": f"{GOOGLE_AUTHORIZE_URL}?{params}"}


def _validate_granted_scopes(
    raw_scope: Any,
    *,
    required_scopes: Sequence[str] = REQUIRED_GOOGLE_SCOPES,
) -> str | None:
    granted_str = raw_scope if isinstance(raw_scope, str) else None
    if required_scopes:
        granted_set = set(granted_str.split()) if granted_str else set()
        if not set(required_scopes).issubset(granted_set):
            raise FirebaseAuthError(
                "insufficient_scope",
                "Google OAuth grant is missing required scopes: "
                "firebase.readonly, monitoring.read, logging.read",
            )
    return granted_str


def _exchange_code(
    *,
    code: str,
    code_verifier: str,
    config: GoogleOAuthConfig,
    http_client: HttpClient,
) -> dict[str, Any]:
    try:
        status, body = http_client.request(
            "POST",
            GOOGLE_TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": config.redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
    except Exception:
        raise FirebaseAuthError("unavailable", "Google OAuth token endpoint unreachable") from None

    if status in (400, 401):
        raise FirebaseAuthError("token_exchange_failed", "Google rejected authorization code")
    if status == 403:
        raise FirebaseAuthError("forbidden", "Google denied OAuth access")
    if status == 429:
        raise FirebaseAuthError("rate_limited", "Google OAuth rate limit exceeded")
    if status != 200:
        raise FirebaseAuthError("unavailable", f"Google OAuth token exchange returned HTTP {status}")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise FirebaseAuthError("unavailable", "Google OAuth token response was not valid JSON") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str) or not payload["access_token"]:
        raise FirebaseAuthError("token_exchange_failed", "Google OAuth token response missing access_token")
    return payload


def list_firebase_projects(
    access_token: str,
    http_client: HttpClient,
    *,
    max_pages: int = 10,
) -> list[dict[str, Any]]:
    """List accessible active Firebase projects via Firebase Management API."""
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("access_token is required")
    projects: list[dict[str, Any]] = []
    page_token: str | None = None

    for _ in range(max_pages):
        params = {"pageToken": page_token} if page_token else None
        try:
            status, body = http_client.request(
                "GET",
                FIREBASE_PROJECTS_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
            )
        except Exception:
            raise FirebaseAuthError("unavailable", "Firebase Management API unreachable") from None

        if status == 401:
            raise FirebaseAuthError("token_expired", "Google OAuth access token expired or invalid")
        if status == 403:
            raise FirebaseAuthError(
                "forbidden",
                "Missing firebase.readonly scope or IAM permission on Firebase project",
            )
        if status == 429:
            raise FirebaseAuthError("rate_limited", "Firebase Management API rate limit exceeded")
        if status != 200:
            raise FirebaseAuthError("unavailable", f"Firebase Management API returned HTTP {status}")

        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            raise FirebaseAuthError("unavailable", "Firebase projects response was not valid JSON") from None
        if not isinstance(payload, Mapping):
            raise FirebaseAuthError("unavailable", "Firebase projects response must be an object")

        raw_results = payload.get("results")
        if raw_results is not None and not isinstance(raw_results, list):
            raise FirebaseAuthError("unavailable", "Firebase projects response field 'results' must be a list")
        for proj in raw_results or []:
            if not isinstance(proj, Mapping):
                continue
            state = proj.get("state")
            if isinstance(state, str) and state.upper() != "ACTIVE":
                continue
            projects.append(dict(proj))

        next_token = payload.get("nextPageToken")
        if not isinstance(next_token, str) or not next_token:
            break
        page_token = next_token

    return projects


def _pick_project(projects: list[dict[str, Any]], project_id: str | None) -> tuple[str, str]:
    if not projects:
        raise FirebaseAuthError("no_projects", "No active Firebase projects accessible")
    if project_id is not None:
        for proj in projects:
            pid = proj.get("projectId")
            if pid == project_id:
                return str(pid), str(proj.get("displayName") or pid)
        raise FirebaseAuthError("project_not_found", "Requested Firebase project was not accessible")
    if len(projects) > 1:   # what is connected becomes visible: never guess which one
        raise FirebaseAuthError("several_projects", "Several Firebase projects are accessible and none was chosen")
    first = projects[0]
    pid = first.get("projectId")
    if not isinstance(pid, str) or not pid:
        raise FirebaseAuthError("unavailable", "Firebase project entry missing projectId")
    return pid, str(first.get("displayName") or pid)


def handle_callback(
    *,
    workspace: str,
    code: str | None = None,
    state: str,
    config: GoogleOAuthConfig,
    state_store: OAuthStateStore,
    secret_store: TokenSecretStore,
    http_client: HttpClient,
    connection_id: str,
    project_id: str | None = None,
    required_scopes: Sequence[str] = REQUIRED_GOOGLE_SCOPES,
    error: str | None = None,
    error_description: str | None = None,
    redirect_uri: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Complete Google OAuth callback, validate scopes/project, encrypt tokens, and return Connection."""
    del error_description  # Keep auth errors sanitized without raw upstream messages.
    if not workspace or not connection_id:
        raise ValueError("authenticated workspace and connection_id are required")
    if not isinstance(state, str) or not state:
        raise ValueError("OAuth state is required")
    _validate_config(config)
    if redirect_uri is not None and redirect_uri != config.redirect_uri:
        raise FirebaseAuthError(
            "redirect_uri_mismatch",
            "OAuth redirect_uri does not match configured callback",
        )

    code_verifier = state_store.consume_pending(workspace, state)
    if error:
        raise FirebaseAuthError(
            "access_denied" if error == "access_denied" else "oauth_error",
            "Google OAuth authorization was cancelled or denied",
        )
    if not isinstance(code, str) or not code:
        raise ValueError("OAuth code is required")

    tokens = _exchange_code(
        code=code,
        code_verifier=code_verifier,
        config=config,
        http_client=http_client,
    )
    stored_scope = _validate_granted_scopes(tokens.get("scope"), required_scopes=required_scopes)
    projects = list_firebase_projects(tokens["access_token"], http_client)
    selected_id, display_name = _pick_project(projects, project_id)

    secret_store.store_tokens(
        workspace,
        connection_id,
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token"),
            "expires_in": tokens.get("expires_in"),
            "token_type": tokens.get("token_type", "Bearer"),
            "scope": stored_scope,
            "project_id": selected_id,
            "updated_at": _utc_iso(now),
        },
    )

    return {
        "id": connection_id,
        "provider": "firebase",
        "name": display_name,
        "externalAccountId": selected_id,
        "status": "connected",
        "lastSyncAt": _utc_iso(now),
    }


def refresh_access_token(
    *,
    workspace: str,
    connection_id: str,
    config: GoogleOAuthConfig,
    secret_store: TokenSecretStore,
    http_client: HttpClient,
    required_scopes: Sequence[str] = REQUIRED_GOOGLE_SCOPES,
    now: datetime | None = None,
) -> str:
    """Refresh an expired Google OAuth access token using the stored refresh_token."""
    if not workspace or not connection_id:
        raise ValueError("authenticated workspace and connection_id are required")
    _validate_config(config)

    stored = secret_store.get_tokens(workspace, connection_id)
    stored_refresh = stored.get("refresh_token")
    if not isinstance(stored_refresh, str) or not stored_refresh:
        raise FirebaseAuthError("token_expired", "No refresh_token stored for Firebase connection")

    try:
        status, body = http_client.request(
            "POST",
            GOOGLE_TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "refresh_token": stored_refresh,
                "grant_type": "refresh_token",
            },
        )
    except Exception:
        raise FirebaseAuthError("unavailable", "Google OAuth token endpoint unreachable") from None

    if status in (400, 401):
        raise FirebaseAuthError(
            "token_expired",
            "Google OAuth refresh token expired or revoked (reconnect required)",
        )
    if status == 403:
        raise FirebaseAuthError("forbidden", "Google denied OAuth token refresh")
    if status == 429:
        raise FirebaseAuthError("rate_limited", "Google OAuth token refresh rate limit exceeded")
    if status != 200:
        raise FirebaseAuthError("unavailable", f"Google OAuth token refresh returned HTTP {status}")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise FirebaseAuthError("unavailable", "Google OAuth token refresh response was not valid JSON") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str) or not payload["access_token"]:
        raise FirebaseAuthError("token_expired", "Google OAuth refresh response missing access_token")

    if "scope" in payload:
        refreshed_scope = _validate_granted_scopes(payload.get("scope"), required_scopes=required_scopes)
    else:
        refreshed_scope = stored.get("scope")
    new_refresh = payload.get("refresh_token")
    stored_refresh_next = new_refresh if isinstance(new_refresh, str) and new_refresh else stored_refresh

    secret_store.store_tokens(
        workspace,
        connection_id,
        {
            "access_token": payload["access_token"],
            "refresh_token": stored_refresh_next,
            "expires_in": payload.get("expires_in", stored.get("expires_in")),
            "token_type": payload.get("token_type", stored.get("token_type", "Bearer")),
            "scope": refreshed_scope,
            "project_id": stored.get("project_id"),
            "updated_at": _utc_iso(now),
        },
    )
    return str(payload["access_token"])


def mark_connection_error(
    connection: Mapping[str, Any],
    error: Exception,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return an OpenAPI-valid Connection marked as 'error' with a clear sanitized message."""
    if connection.get("provider") != "firebase":
        raise ValueError("connection must be a Firebase connection")
    for field in ("id", "name", "externalAccountId"):
        val = connection.get(field)
        if not isinstance(val, str) or not val:
            raise ValueError(f"connection.{field} is required")

    code = getattr(error, "code", None)
    if code in ("token_expired", "unauthorized"):
        detail = (
            "La autorización de Google caducó o fue revocada (en apps en modo Testing "
            "expira a los 7 días). Vuelve a conectar tu proyecto de Firebase."
        )
    elif code == "insufficient_scope":
        detail = (
            "Faltan permisos de lectura en Google OAuth (firebase.readonly, monitoring.read y logging.read)."
        )
    elif code == "forbidden":
        detail = (
            "Tu cuenta no tiene permisos IAM suficientes sobre este proyecto Firebase "
            "(se recomienda Visor de Cloud Monitoring y Cloud Logging)."
        )
    elif code == "rate_limited":
        detail = "Google limitó temporalmente las consultas de telemetría. Intenta de nuevo en un minuto."
    else:
        detail = "No fue posible consultar el proyecto Firebase. Revisa la conexión e intenta de nuevo."

    updated = {
        "id": connection["id"],
        "provider": "firebase",
        "name": connection["name"],
        "externalAccountId": connection["externalAccountId"],
        "status": "error",
        "lastSyncAt": _utc_iso(now),
        "error": detail,
    }
    return updated
