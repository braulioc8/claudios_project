"""Connect and read Supabase and Firebase: gives their connectors tokens, an HTTP client and storage."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
import secrets as random
import time
from typing import Any, Callable, Mapping
import urllib.error
import urllib.parse
import urllib.request

from backend.connectors import firebase, supabase
from .oauth_settings import OAuthClientSecretError

SCRAPE_SECONDS = 30   # Supabase allows 10 metric reads a minute per project, and opening a service takes two
log = logging.getLogger(__name__)


class Http:
    """The `HttpClient` the connectors ask for, on the standard library."""

    def __init__(self) -> None:
        self._scrapes: dict[str, tuple[float, tuple[int, str]]] = {}

    def request(self, method: str, url: str, *, headers: Mapping[str, str] | None = None,
                params: Mapping[str, str] | None = None, data: Mapping[str, str] | None = None,
                json_body: Mapping[str, Any] | None = None, timeout_seconds: float = 10.0) -> tuple[int, str]:
        scrape = method == "GET" and url.endswith("/analytics/endpoints/metrics")
        saved = self._scrapes.get(url)
        if scrape and saved and saved[0] > time.monotonic():
            return saved[1]
        body = (json.dumps(json_body) if json_body is not None
                else urllib.parse.urlencode(data) if data is not None else None)
        request = urllib.request.Request(
            f"{url}?{urllib.parse.urlencode(params)}" if params else url, method=method,
            data=body.encode() if body is not None else None,
            headers={"User-Agent": "cloud-dashboard/1.0", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                answer = response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:   # the connectors give each status its meaning
            return error.code, error.read().decode("utf-8", "replace")
        if scrape:
            self._scrapes[url] = time.monotonic() + SCRAPE_SECONDS, answer
        return answer


class OAuthAccounts:
    """One provider. `project` picks one when the person who authorizes has access to several."""

    def __init__(self, provider: str, *, workspace: str, client_id: str, client_secret: str, base_url: str,
                 states: Any, secrets: Any, http: Any, project: str | None = None,
                 client_secret_loader: Callable[[], str] | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._provider, self._workspace, self._states, self._http = provider, workspace, states, http
        self._client_secret_loader = client_secret_loader
        self._client_secret_error: OAuthClientSecretError | None = None
        self._api = {"supabase": supabase, "firebase": firebase}[provider]
        config = {"supabase": supabase.SupabaseOAuthConfig, "firebase": firebase.GoogleOAuthConfig}[provider]
        self._config = config(client_id, client_secret, f"{base_url}/connections/{provider}/callback")
        self._project = {{"supabase": "project_ref", "firebase": "project_id"}[provider]: project or None}
        self._client, self._tokens = secrets, self._api.SecretsManagerTokenStore(secrets)
        self._clock, self._sleep = clock, sleep
        self._saved: dict[str, Mapping[str, Any]] = {}   # reused while the Lambda stays warm

    @property
    def can_connect(self) -> bool:
        return self._ensure_client_secret()

    @property
    def connection_error(self) -> OAuthClientSecretError | None:
        """The last sanitized client-secret failure, if a connect/read check just encountered one."""
        return self._client_secret_error

    def _ensure_client_secret(self) -> bool:
        """Load a missing secret on demand; failures are retried on the next OAuth/read operation."""
        if self._config.client_secret:
            self._client_secret_error = None
            return True
        if self._client_secret_loader is None:
            self._client_secret_error = OAuthClientSecretError(self._provider, "secret_not_configured")
            return False
        try:
            client_secret = self._client_secret_loader()
        except OAuthClientSecretError as error:
            self._client_secret_error = error
            log.error("OAuth client secret is unavailable",
                      extra={"provider": self._provider, "reason": error.reason})
            return False
        if not client_secret:
            self._client_secret_error = OAuthClientSecretError(self._provider, "secret_value_missing")
            return False
        self._config = type(self._config)(self._config.client_id, client_secret, self._config.redirect_uri)
        self._client_secret_error = None
        return True

    def _require_client_secret(self) -> None:
        if self._ensure_client_secret():
            return
        if self._client_secret_error is not None:
            raise self._client_secret_error
        raise OAuthClientSecretError(self._provider, "secret_not_configured")

    # Connecting

    def start(self) -> dict[str, str]:
        self._require_client_secret()
        return self._api.start_connect(workspace=self._workspace, config=self._config, state_store=self._states)

    def finish(self, query: Mapping[str, str], existing: list[dict[str, Any]]) -> dict[str, Any]:
        """The provider sent the person back: exchange the code. Connecting a project again keeps its id."""
        self._require_client_secret()
        connection = self._api.handle_callback(
            workspace=self._workspace, code=query.get("code"), state=query.get("state", ""), error=query.get("error"),
            config=self._config, state_store=self._states, secret_store=self._tokens, http_client=self._http,
            connection_id=f"{self._provider}-{random.token_hex(6)}", now=self._clock(), **self._project)
        connection.pop("lastSyncAt", None)   # nobody keeps it up to date; each value says when it was read
        same = next((c for c in existing if c["provider"] == self._provider
                     and c.get("externalAccountId") == connection["externalAccountId"]), None)
        if same:
            self._tokens.store_tokens(self._workspace, same["id"],
                                      self._tokens.get_tokens(self._workspace, connection["id"]))
            self.remove(connection["id"])
            self.reset(same["id"])
            connection["id"] = same["id"]
        return connection

    def remove(self, id_: str) -> None:
        self.reset(id_)
        try:
            self._client.delete_secret(SecretId=f"claudios/{self._provider}/{self._workspace}/{id_}",
                                       ForceDeleteWithoutRecovery=True)
        except self._client.exceptions.ResourceNotFoundException:
            pass

    def reset(self, id_: str) -> None:
        self._saved.pop(id_, None)

    # Tokens

    def _expired(self, tokens: Mapping[str, Any]) -> bool:
        written = datetime.fromisoformat(tokens["updated_at"])
        return written + timedelta(seconds=tokens.get("expires_in") or 3600) <= self._clock() + timedelta(minutes=5)

    def _grant(self, connection: Mapping[str, Any]) -> Mapping[str, Any]:
        id_ = connection["id"]
        tokens = self._saved.get(id_)
        if tokens is None or self._expired(tokens):
            tokens = self._tokens.get_tokens(self._workspace, id_)   # another Lambda may have renewed them
            if self._expired(tokens):
                tokens = self._refresh(id_)
            self._saved[id_] = tokens
        return tokens

    def _refresh(self, id_: str) -> Mapping[str, Any]:
        self._require_client_secret()
        try:
            self._api.refresh_access_token(workspace=self._workspace, connection_id=id_, config=self._config,
                                           secret_store=self._tokens, http_client=self._http, now=self._clock())
        except RuntimeError:
            # A refresh token works once. If another Lambda used it at the same time, its tokens are being saved.
            self._sleep(1)
            tokens = self._tokens.get_tokens(self._workspace, id_)
            if self._expired(tokens):
                raise
            return tokens
        return self._tokens.get_tokens(self._workspace, id_)

    # Reading

    def _access(self, connection: Mapping[str, Any]) -> dict[str, Any]:
        tokens = self._grant(connection)
        access = {"access_token": tokens["access_token"], "http_client": self._http}
        if self._provider == "supabase":
            access["allowed_project_refs"] = tokens.get("project_refs")
        return access

    def services(self, connection: Mapping[str, Any]) -> list[dict[str, Any]]:
        return self._api.discover(connection, now=self._clock(), **self._access(connection))

    def service_metrics(self, connection: Mapping[str, Any], service_id: str) -> list[dict[str, Any]]:
        return self._api.list_service_metrics(connection, service_id, **self._access(connection))

    def query(self, connections: Mapping[str, Mapping[str, Any]], refs: list[dict[str, Any]], start: datetime,
              end: datetime, period: int) -> list[dict[str, Any]]:
        # Supabase gives one value dated now, and `end` is when the browser asked: without this it is out of range.
        now = self._clock()
        if timedelta(0) < now - end <= timedelta(minutes=2):
            end = now
        return self._api.query(refs, start, end, connections=connections, http_client=self._http, now=now,
                               period_seconds=period, token_provider=lambda c: self._grant(c)["access_token"])

    def costs(self, connection: Mapping[str, Any], start: date, end: date) -> list[dict[str, Any]]:
        return []   # neither provider tells what it charges, and a guess would be added to the real total

    def logs(self, connection: Mapping[str, Any], **filters: Any) -> list[dict[str, Any]]:
        return self._api.logs(connection, now=self._clock(), **filters, **self._access(connection))
