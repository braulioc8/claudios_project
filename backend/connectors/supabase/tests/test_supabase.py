"""Unit tests for the Supabase connector using simulated HTTP and botocore Stubber."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import unittest
from urllib.parse import parse_qs, urlsplit

import boto3
from botocore.stub import ANY, Stubber
from jsonschema import Draft202012Validator
import yaml

from backend.connectors.supabase import (
    DynamoDBOAuthStateStore,
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
    REQUIRED_OAUTH_SCOPES,
    SecretsManagerTokenStore,
    SupabaseApiError,
    SupabaseAuthError,
    SupabaseOAuthConfig,
    costs,
    discover,
    handle_callback,
    list_service_metrics,
    logs,
    parse_prometheus_text,
    query,
    refresh_access_token,
    start_connect,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
CONFIG = SupabaseOAuthConfig(
    client_id="sb-oauth-client-example",
    client_secret="sb-oauth-secret-example",
    redirect_uri="https://api.example.invalid/connections/supabase/callback",
)

PROMETHEUS_SAMPLE = """
# HELP pg_stat_database_numbackends Number of backends currently connected
# TYPE pg_stat_database_numbackends gauge
pg_stat_database_numbackends{datname="postgres"} 12
pg_stat_database_xact_commit{datname="postgres"} 450
pg_stat_database_custom_cache_hit{datname="postgres"} 0.99
rest_requests_total{method="GET"} 1200
rest_requests_total{method="POST"} 80
rest_errors_total{status="429"} 4
# Ignore non-finite samples
pg_broken_metric NaN
""".strip()


class FakeHttpClient:
    """In-memory programmable HTTP client recording every request."""

    def __init__(self, routes: dict[tuple[str, str], list[tuple[int, str]]]) -> None:
        self._routes = {k: list(v) for k, v in routes.items()}
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        headers=None,
        params=None,
        data=None,
        timeout_seconds: float = 10.0,
    ) -> tuple[int, str]:
        self.calls.append({
            "method": method,
            "url": url,
            "headers": dict(headers or {}),
            "params": dict(params or {}),
            "data": dict(data or {}),
        })
        queue = self._routes.get((method, url))
        if not queue:
            raise AssertionError(f"Unexpected HTTP call: {method} {url}")
        return queue.pop(0)


def _schema_validator(schema_name: str, *, is_list: bool = False) -> Draft202012Validator:
    spec = yaml.safe_load((REPO_ROOT / "contract" / "openapi.yaml").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    item = {"$ref": f"#/components/schemas/{schema_name}"}
    body = {"type": "array", "items": item} if is_list else item
    return Draft202012Validator({**body, "components": {"schemas": schemas}})


class SupabaseConnectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 12, 18, 0, 0, tzinfo=timezone.utc)
        self.connection = {
            "id": "conn-sb-1",
            "provider": "supabase",
            "name": "tienda-escolar",
            "externalAccountId": "abcdefghijklmnop",
            "status": "connected",
        }

    def test_oauth_start_and_callback_pkce_stores_tokens_privately(self) -> None:
        state_store = InMemoryOAuthStateStore()
        secret_store = InMemoryTokenSecretStore()

        started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        self.assertEqual([], list(_schema_validator("ConnectStart").iter_errors(started)))
        self.assertEqual(started["kind"], "oauth")

        parsed = urlsplit(started["url"])
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["client_id"], [CONFIG.client_id])
        self.assertEqual(qs["response_type"], ["code"])
        self.assertEqual(qs["code_challenge_method"], ["S256"])
        # Deprecated scope parameter must not be sent on authorize URL.
        self.assertNotIn("scope", qs)

        state = qs["state"][0]
        verifier = state_store._pending[("ws-1", state)]
        expected_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        self.assertEqual(qs["code_challenge"], [expected_challenge])

        http = FakeHttpClient({
            ("POST", "https://api.supabase.com/v1/oauth/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "sb-access-secret-1",
                        "refresh_token": "sb-refresh-secret-1",
                        "expires_in": 3600,
                        "token_type": "Bearer",
                        "scope": "projects:read analytics:read",
                        "project_refs": ["abcdefghijklmnop"],
                    }),
                )
            ],
            ("GET", "https://api.supabase.com/v1/projects"): [
                (
                    200,
                    json.dumps([
                        {
                            "id": "abcdefghijklmnop",
                            "name": "tienda-escolar",
                            "region": "us-east-2",
                            "status": "ACTIVE_HEALTHY",
                        }
                    ]),
                )
            ],
        })

        # Cross-workspace or invalid state fails before making any HTTP calls.
        with self.assertRaises(SupabaseAuthError) as wrong_ws:
            handle_callback(
                workspace="ws-other",
                code="auth-code",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )
        self.assertEqual(wrong_ws.exception.code, "invalid_state")
        self.assertEqual(http.calls, [])

        connection = handle_callback(
            workspace="ws-1",
            code="auth-code",
            state=state,
            config=CONFIG,
            state_store=state_store,
            secret_store=secret_store,
            http_client=http,
            connection_id="conn-sb-1",
            now=self.now,
        )
        self.assertEqual([], list(_schema_validator("Connection").iter_errors(connection)))
        self.assertEqual(connection["status"], "connected")
        self.assertEqual(connection["externalAccountId"], "abcdefghijklmnop")
        self.assertNotIn("sb-access-secret-1", repr(connection))
        self.assertNotIn("sb-refresh-secret-1", repr(connection))

        # Replaying the same OAuth state fails.
        with self.assertRaises(SupabaseAuthError):
            handle_callback(
                workspace="ws-1",
                code="auth-code",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )

        stored = secret_store.get_tokens("ws-1", "conn-sb-1")
        self.assertEqual(stored["access_token"], "sb-access-secret-1")
        self.assertEqual(stored["scope"], "projects:read analytics:read")
        self.assertEqual(stored["project_refs"], ["abcdefghijklmnop"])
        self.assertEqual(stored["project_ref"], "abcdefghijklmnop")

    def test_oauth_cancel_redirect_mismatch_and_refresh_token(self) -> None:
        state_store = InMemoryOAuthStateStore()
        secret_store = InMemoryTokenSecretStore()
        started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        state = parse_qs(urlsplit(started["url"]).query)["state"][0]
        http = FakeHttpClient({})

        # Mismatched redirect_uri fails before consuming state or calling HTTP.
        with self.assertRaises(SupabaseAuthError) as bad_redirect:
            handle_callback(
                workspace="ws-1",
                code="auth-code",
                state=state,
                redirect_uri="https://attacker.invalid/callback",
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )
        self.assertEqual(bad_redirect.exception.code, "redirect_uri_mismatch")
        self.assertEqual(http.calls, [])

        # Cancelled authorization consumes state so it cannot be replayed.
        with self.assertRaises(SupabaseAuthError) as denied:
            handle_callback(
                workspace="ws-1",
                state=state,
                error="access_denied",
                error_description="user cancelled",
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )
        self.assertEqual(denied.exception.code, "access_denied")
        with self.assertRaises(SupabaseAuthError) as replay:
            handle_callback(
                workspace="ws-1",
                code="auth-code",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )
        self.assertEqual(replay.exception.code, "invalid_state")

        # Token refresh rotates access token while preserving grant metadata.
        secret_store.store_tokens(
            "ws-1",
            "conn-sb-1",
            {
                "access_token": "old-tok",
                "refresh_token": "ref-1",
                "scope": "projects:read analytics:read",
                "project_refs": ["abcdefghijklmnop"],
                "project_ref": "abcdefghijklmnop",
            },
        )
        refresh_http = FakeHttpClient({
            ("POST", "https://api.supabase.com/v1/oauth/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "new-tok",
                        "refresh_token": "ref-2",
                        "expires_in": 3600,
                    }),
                ),
                (401, "{}"),
            ]
        })
        new_token = refresh_access_token(
            workspace="ws-1",
            connection_id="conn-sb-1",
            config=CONFIG,
            secret_store=secret_store,
            http_client=refresh_http,
            now=self.now,
        )
        self.assertEqual(new_token, "new-tok")
        updated = secret_store.get_tokens("ws-1", "conn-sb-1")
        self.assertEqual(updated["refresh_token"], "ref-2")
        self.assertEqual(updated["project_refs"], ["abcdefghijklmnop"])
        self.assertEqual(updated["scope"], "projects:read analytics:read")

        with self.assertRaises(SupabaseAuthError) as expired:
            refresh_access_token(
                workspace="ws-1",
                connection_id="conn-sb-1",
                config=CONFIG,
                secret_store=secret_store,
                http_client=refresh_http,
                now=self.now,
            )
        self.assertEqual(expired.exception.code, "unauthorized")

    def test_oauth_insufficient_scope_rejected_before_storing(self) -> None:
        self.assertEqual(REQUIRED_OAUTH_SCOPES, ("projects:read", "analytics:read"))
        for bad_scope_payload in (
            {"access_token": "tok-partial", "scope": "projects:read"},
            {"access_token": "tok-missing-scope"},
        ):
            state_store = InMemoryOAuthStateStore()
            secret_store = InMemoryTokenSecretStore()
            started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
            state = parse_qs(urlsplit(started["url"]).query)["state"][0]
            http = FakeHttpClient({
                ("POST", "https://api.supabase.com/v1/oauth/token"): [
                    (200, json.dumps(bad_scope_payload))
                ]
            })
            with self.assertRaises(SupabaseAuthError) as caught:
                handle_callback(
                    workspace="ws-1",
                    code="auth-code",
                    state=state,
                    config=CONFIG,
                    state_store=state_store,
                    secret_store=secret_store,
                    http_client=http,
                    connection_id="conn-sb-1",
                    now=self.now,
                )
            self.assertEqual(caught.exception.code, "insufficient_scope")
            # Must fail before calling /v1/projects or persisting tokens.
            self.assertEqual(len(http.calls), 1)
            with self.assertRaises(SupabaseAuthError):
                secret_store.get_tokens("ws-1", "conn-sb-1")

    def test_dynamodb_oauth_state_store_shared_two_instances(self) -> None:
        ddb = boto3.client(
            "dynamodb",
            region_name="us-east-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        store_a = DynamoDBOAuthStateStore(ddb, "claudios-cache", now_fn=lambda: self.now)
        store_b = DynamoDBOAuthStateStore(ddb, "claudios-cache", now_fn=lambda: self.now)
        secret_store = InMemoryTokenSecretStore()
        now_epoch = int(self.now.timestamp())
        http = FakeHttpClient({
            ("POST", "https://api.supabase.com/v1/oauth/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "sb-tok-ddb",
                        "refresh_token": "sb-ref-ddb",
                        "scope": "projects:read analytics:read",
                    }),
                )
            ],
            ("GET", "https://api.supabase.com/v1/projects"): [
                (
                    200,
                    json.dumps([
                        {
                            "id": "abcdefghijklmnop",
                            "name": "tienda-escolar",
                            "region": "us-east-2",
                            "status": "ACTIVE_HEALTHY",
                        }
                    ]),
                )
            ],
        })

        with Stubber(ddb) as stub:
            stub.add_response(
                "put_item",
                {},
                expected_params={
                    "TableName": "claudios-cache",
                    "Item": ANY,
                    "ConditionExpression": "attribute_not_exists(#pk)",
                    "ExpressionAttributeNames": {"#pk": "pk"},
                },
            )
            started = start_connect(workspace="ws-1", config=CONFIG, state_store=store_a)
            state = parse_qs(urlsplit(started["url"]).query)["state"][0]
            delete_params = {
                "TableName": "claudios-cache",
                "Key": {"pk": {"S": f"oauth#supabase#ws-1#{state}"}},
                "ConditionExpression": "attribute_exists(#pk) AND #ttl > :now",
                "ExpressionAttributeNames": {"#pk": "pk", "#ttl": "ttl"},
                "ExpressionAttributeValues": {":now": {"N": str(now_epoch)}},
                "ReturnValues": "ALL_OLD",
            }
            stub.add_response(
                "delete_item",
                {"Attributes": {"code_verifier": {"S": "verifier-shared-from-a"}}},
                expected_params=delete_params,
            )
            stub.add_client_error(
                "delete_item",
                service_error_code="ConditionalCheckFailedException",
                expected_params=delete_params,
            )

            connection = handle_callback(
                workspace="ws-1",
                code="auth-code",
                state=state,
                config=CONFIG,
                state_store=store_b,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-sb-1",
                now=self.now,
            )
            self.assertEqual(connection["status"], "connected")
            self.assertEqual(http.calls[0]["data"]["code_verifier"], "verifier-shared-from-a")

            with self.assertRaises(SupabaseAuthError) as replay:
                store_b.consume_pending("ws-1", state)
            self.assertEqual(replay.exception.code, "invalid_state")
            stub.assert_no_pending_responses()

    def test_secrets_manager_token_store_botocore_stub(self) -> None:
        sm = boto3.client(
            "secretsmanager",
            region_name="us-east-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        store = SecretsManagerTokenStore(sm)
        payload = {"access_token": "tok-1", "refresh_token": "ref-1"}
        secret_str = json.dumps(payload, separators=(",", ":"))
        secret_name = "claudios/supabase/ws-1/conn-sb-1"

        with Stubber(sm) as stub:
            stub.add_client_error(
                "put_secret_value",
                service_error_code="ResourceNotFoundException",
                expected_params={"SecretId": secret_name, "SecretString": secret_str},
            )
            stub.add_response(
                "create_secret",
                {"ARN": "arn:aws:secretsmanager:us-east-2:111122223333:secret:sb-1"},
                expected_params={
                    "Name": secret_name,
                    "SecretString": secret_str,
                    "Description": "Encrypted OAuth tokens for Claudios Supabase connection",
                },
            )
            stub.add_response(
                "get_secret_value",
                {"SecretString": secret_str},
                expected_params={"SecretId": secret_name},
            )

            arn = store.store_tokens("ws-1", "conn-sb-1", payload)
            loaded = store.get_tokens("ws-1", "conn-sb-1")
            self.assertIn("secretsmanager", arn)
            self.assertEqual(loaded, payload)
            stub.assert_no_pending_responses()

    def test_discover_maps_project_health_and_validates_contract(self) -> None:
        for sb_status, expected_health in (
            ("ACTIVE_HEALTHY", "ok"),
            ("COMING_UP", "warning"),
            ("INACTIVE", "alarm"),
            ("SOMETHING_NEW", "unknown"),
        ):
            http = FakeHttpClient({
                ("GET", "https://api.supabase.com/v1/projects"): [
                    (
                        200,
                        json.dumps([
                            {
                                "id": "abcdefghijklmnop",
                                "name": "tienda-escolar",
                                "region": "us-east-2",
                                "status": sb_status,
                            }
                        ]),
                    )
                ]
            })
            services = discover(self.connection, access_token="tok", http_client=http, now=self.now)
            self.assertEqual(len(services), 2)
            self.assertEqual([], list(_schema_validator("Service", is_list=True).iter_errors(services)))
            self.assertEqual([s["key"] for s in services], ["supabase/database", "supabase/api"])
            for svc in services:
                self.assertEqual(svc["health"], expected_health)
                self.assertEqual(svc["provenance"], {"origin": "real", "fetchedAt": "2026-12-12T18:00:00Z"})

    def test_project_refs_grant_boundary_enforced(self) -> None:
        state_store = InMemoryOAuthStateStore()
        secret_store = InMemoryTokenSecretStore()
        started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        state = parse_qs(urlsplit(started["url"]).query)["state"][0]
        oauth_http = FakeHttpClient({
            ("POST", "https://api.supabase.com/v1/oauth/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "tok-scoped",
                        "scope": "projects:read analytics:read",
                        "project_refs": ["other-ref"],
                    }),
                )
            ]
        })
        with self.assertRaises(SupabaseAuthError) as out_of_scope:
            handle_callback(
                workspace="ws-1",
                code="code-1",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=oauth_http,
                connection_id="conn-sb-1",
                project_ref="abcdefghijklmnop",
                now=self.now,
            )
        self.assertEqual(out_of_scope.exception.code, "project_not_granted")

        empty_http = FakeHttpClient({})
        for fn in (
            lambda: discover(
                self.connection,
                access_token="tok",
                http_client=empty_http,
                allowed_project_refs=["other-ref"],
                now=self.now,
            ),
            lambda: list_service_metrics(
                self.connection,
                "conn-sb-1:supabase/database",
                access_token="tok",
                http_client=empty_http,
                allowed_project_refs=["other-ref"],
            ),
            lambda: query(
                [
                    {
                        "connectionId": "conn-sb-1",
                        "service": "supabase/database",
                        "metric": "pg_stat_database_numbackends",
                        "stat": "Average",
                    }
                ],
                self.now - timedelta(minutes=30),
                self.now,
                connections={"conn-sb-1": self.connection},
                token_provider=lambda _conn: "tok",
                http_client=empty_http,
                allowed_project_refs_by_connection={"conn-sb-1": ["other-ref"]},
                now=self.now,
            ),
            lambda: logs(
                self.connection,
                access_token="tok",
                http_client=empty_http,
                allowed_project_refs=["other-ref"],
                now=self.now,
            ),
        ):
            with self.assertRaises(SupabaseApiError) as caught:
                fn()
            self.assertEqual(caught.exception.code, "project_not_granted")
        self.assertEqual(empty_http.calls, [])

    def test_prometheus_malformed_lines_and_snapshot_fetched_at_timestamp(self) -> None:
        malformed = "\n".join([
            "missing_value",
            "unclosed{label=\"x\" 1",
            "not_a_number{datname=\"postgres\"} abc",
            "pg_inf +Inf",
            "pg_neg_inf -Inf",
            "pg_nan NaN",
            PROMETHEUS_SAMPLE,
        ])
        samples = parse_prometheus_text(malformed)
        self.assertEqual(len(samples), 6)

        metrics_url = "https://api.supabase.com/v1/projects/abcdefghijklmnop/analytics/endpoints/metrics"
        # Out-of-range query (to_dt < now) returns empty points without emitting out-of-range samples or scraping.
        out_of_range_http = FakeHttpClient({})
        earlier = self.now - timedelta(minutes=15)
        past_series = query(
            [
                {
                    "connectionId": "conn-sb-1",
                    "service": "supabase/database",
                    "metric": "pg_stat_database_numbackends",
                    "dimensions": {"datname": "postgres"},
                    "stat": "Average",
                }
            ],
            self.now - timedelta(hours=2),
            earlier,
            connections={"conn-sb-1": self.connection},
            token_provider=lambda _conn: "tok",
            http_client=out_of_range_http,
            now=self.now,
        )
        self.assertEqual([], list(_schema_validator("Series", is_list=True).iter_errors(past_series)))
        self.assertEqual(past_series[0]["points"], [])
        self.assertEqual(past_series[0]["provenance"]["fetchedAt"], "2026-12-12T18:00:00Z")
        self.assertEqual(out_of_range_http.calls, [])

        # In-range query (from_dt <= now <= to_dt) timestamps the snapshot with real fetchedAt.
        http = FakeHttpClient({("GET", metrics_url): [(200, PROMETHEUS_SAMPLE)]})
        series = query(
            [
                {
                    "connectionId": "conn-sb-1",
                    "service": "supabase/database",
                    "metric": "pg_stat_database_numbackends",
                    "dimensions": {"datname": "postgres"},
                    "stat": "Average",
                }
            ],
            self.now - timedelta(minutes=30),
            self.now,
            connections={"conn-sb-1": self.connection},
            token_provider=lambda _conn: "tok",
            http_client=http,
            now=self.now,
        )
        self.assertEqual(series[0]["points"], [{"t": "2026-12-12T18:00:00Z", "v": 12.0}])
        self.assertEqual(series[0]["provenance"]["fetchedAt"], "2026-12-12T18:00:00Z")

        # Completely malformed or empty Prometheus payload raises explicit malformed_payload error.
        for bad_prom in ("", "# comment only\nbroken_line_without_value\npg_nan NaN"):
            with self.assertRaises(SupabaseApiError) as bad_parse:
                parse_prometheus_text(bad_prom)
            self.assertEqual(bad_parse.exception.code, "malformed_payload")

        bad_http = FakeHttpClient({("GET", metrics_url): [(200, "broken_line\npg_inf +Inf")]})
        with self.assertRaises(SupabaseApiError) as bad_query:
            query(
                [
                    {
                        "connectionId": "conn-sb-1",
                        "service": "supabase/database",
                        "metric": "pg_stat_database_numbackends",
                        "stat": "Average",
                    }
                ],
                self.now - timedelta(hours=1),
                self.now,
                connections={"conn-sb-1": self.connection},
                token_provider=lambda _conn: "tok",
                http_client=bad_http,
                now=self.now,
            )
        self.assertEqual(bad_query.exception.code, "malformed_payload")

    def test_discover_401_refreshes_access_token_and_retries(self) -> None:
        secret_store = InMemoryTokenSecretStore()
        secret_store.store_tokens(
            "ws-1",
            "conn-sb-1",
            {
                "access_token": "expired-tok",
                "refresh_token": "ref-valid",
                "scope": "projects:read analytics:read",
                "project_ref": "abcdefghijklmnop",
            },
        )
        http = FakeHttpClient({
            ("GET", "https://api.supabase.com/v1/projects"): [
                (401, "{}"),
                (
                    200,
                    json.dumps([
                        {
                            "id": "abcdefghijklmnop",
                            "name": "tienda-escolar",
                            "region": "us-east-2",
                            "status": "ACTIVE_HEALTHY",
                        }
                    ]),
                ),
            ],
            ("POST", "https://api.supabase.com/v1/oauth/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "fresh-tok",
                        "refresh_token": "ref-next",
                        "expires_in": 3600,
                    }),
                )
            ],
        })

        with self.assertRaises(SupabaseApiError) as expired:
            discover(
                self.connection,
                access_token=secret_store.get_tokens("ws-1", "conn-sb-1")["access_token"],
                http_client=http,
                now=self.now,
            )
        self.assertEqual(expired.exception.code, "unauthorized")

        fresh = refresh_access_token(
            workspace="ws-1",
            connection_id="conn-sb-1",
            config=CONFIG,
            secret_store=secret_store,
            http_client=http,
            now=self.now,
        )
        services = discover(self.connection, access_token=fresh, http_client=http, now=self.now)
        self.assertEqual(len(services), 2)
        self.assertEqual(services[0]["health"], "ok")

    def test_prometheus_metrics_and_single_scrape_query(self) -> None:
        samples = parse_prometheus_text(PROMETHEUS_SAMPLE)
        self.assertEqual(len(samples), 6)

        metrics_url = "https://api.supabase.com/v1/projects/abcdefghijklmnop/analytics/endpoints/metrics"
        http = FakeHttpClient({
            ("GET", metrics_url): [
                (200, PROMETHEUS_SAMPLE),
                (200, PROMETHEUS_SAMPLE),
            ]
        })

        descriptors = list_service_metrics(
            self.connection,
            "conn-sb-1:supabase/database",
            access_token="tok",
            http_client=http,
        )
        self.assertEqual([], list(_schema_validator("MetricDescriptor", is_list=True).iter_errors(descriptors)))
        self.assertEqual(
            [(d["ref"]["metric"], d["curated"]) for d in descriptors],
            [
                ("pg_stat_database_numbackends", True),
                ("pg_stat_database_xact_commit", True),
                ("pg_stat_database_custom_cache_hit", False),
            ],
        )

        series = query(
            [
                {
                    "connectionId": "conn-sb-1",
                    "service": "supabase/database",
                    "metric": "pg_stat_database_numbackends",
                    "dimensions": {"datname": "postgres"},
                    "stat": "Average",
                },
                {
                    "connectionId": "conn-sb-1",
                    "service": "supabase/api",
                    "metric": "rest_requests_total",
                    "stat": "Sum",
                },
            ],
            self.now - timedelta(minutes=30),
            self.now,
            connections={"conn-sb-1": self.connection},
            token_provider=lambda _conn: "tok",
            http_client=http,
            now=self.now,
        )
        # Multiple refs for the same project must trigger only 1 extra HTTP scrape.
        self.assertEqual(len(http.calls), 2)
        self.assertEqual([], list(_schema_validator("Series", is_list=True).iter_errors(series)))
        self.assertEqual(series[0]["points"], [{"t": "2026-12-12T18:00:00Z", "v": 12.0}])
        self.assertEqual(series[1]["points"], [{"t": "2026-12-12T18:00:00Z", "v": 1280.0}])

    def test_api_error_categories_for_free_plan_and_rate_limit(self) -> None:
        metrics_url = "https://api.supabase.com/v1/projects/abcdefghijklmnop/analytics/endpoints/metrics"
        for status_code, expected_code in (
            (401, "unauthorized"),
            (402, "plan_or_scope_restricted"),
            (403, "plan_or_scope_restricted"),
            (429, "rate_limited"),
        ):
            http = FakeHttpClient({("GET", metrics_url): [(status_code, "{}")]})
            with self.assertRaises(SupabaseApiError) as caught:
                list_service_metrics(
                    self.connection,
                    "conn-sb-1:supabase/database",
                    access_token="tok",
                    http_client=http,
                )
            self.assertEqual(caught.exception.code, expected_code)

    def test_logs_redacts_secrets_sorts_newest_first_and_checks_json_error(self) -> None:
        logs_url = "https://api.supabase.com/v1/projects/abcdefghijklmnop/analytics/endpoints/logs"
        http = FakeHttpClient({
            ("GET", logs_url): [
                (
                    200,
                    json.dumps({
                        "result": [
                            {
                                "timestamp": "2026-12-12T17:41:40Z",
                                "source": "postgres_logs",
                                "severity_text": "ERROR",
                                "event_message": "connection reset by peer",
                            },
                            {
                                "timestamp": "2026-12-12T17:50:02Z",
                                "source": "edge_logs",
                                "severity_text": "WARNING",
                                "event_message": "POST /rest/v1/orders upstream retry (apikey=sb_secret_1234567890abcdef)",
                            },
                        ],
                        "error": None,
                    }),
                ),
                (200, json.dumps({"result": [], "error": None})),
                (200, json.dumps({"result": None, "error": "invalid SQL query"})),
                (200, json.dumps({"result": None, "error": None})),
                (200, json.dumps({"error": None})),
                (200, "not-valid-json"),
                (
                    200,
                    json.dumps({
                        "result": [{"timestamp": "bad-ts", "source": "edge_logs", "event_message": "oops"}],
                        "error": None,
                    }),
                ),
            ]
        })

        entries = logs(self.connection, access_token="tok", http_client=http, now=self.now)
        self.assertEqual([], list(_schema_validator("LogEntry", is_list=True).iter_errors(entries)))
        self.assertEqual(len(entries), 2)
        sql_all = http.calls[0]["params"]["sql"]
        self.assertIn("from logs where source in ('postgres_logs', 'edge_logs')", sql_all)
        self.assertIn("severity_text", sql_all)
        self.assertIn("order by timestamp desc limit 500", sql_all)
        self.assertEqual(entries[0]["service"], "supabase/api")
        self.assertEqual(entries[0]["level"], "warn")
        self.assertEqual(
            entries[0]["message"],
            "POST /rest/v1/orders upstream retry (apikey=[redacted])",
        )
        self.assertEqual(entries[1]["service"], "supabase/database")
        # severity_text=ERROR must not degrade to info even when message has no error keyword.
        self.assertEqual(entries[1]["level"], "error")

        # Empty list result on filtered query is valid and sends WHERE source = 'edge_logs'.
        empty_entries = logs(
            self.connection,
            access_token="tok",
            http_client=http,
            service="supabase/api",
            lookback_minutes=30,
            now=self.now,
        )
        self.assertEqual(empty_entries, [])
        self.assertIn("from logs where source = 'edge_logs'", http.calls[1]["params"]["sql"])

        # JSON error, null/missing result, malformed JSON, and invalid timestamp all raise SupabaseApiError.
        for expected_code in (
            "unavailable",
            "malformed_payload",
            "malformed_payload",
            "unavailable",
            "unavailable",
        ):
            with self.assertRaises(SupabaseApiError) as err:
                logs(self.connection, access_token="tok", http_client=http, now=self.now)
            self.assertEqual(err.exception.code, expected_code)

        with self.assertRaises(ValueError):
            logs(self.connection, access_token="tok", http_client=http, lookback_minutes=1500, now=self.now)
        with self.assertRaises(ValueError):
            logs(self.connection, access_token="tok", http_client=http, service="supabase/storage", now=self.now)

    def test_costs_returns_empty_by_default_and_estimated_when_configured(self) -> None:
        self.assertEqual(costs(self.connection, "2026-12-01", "2026-12-12", now=self.now), [])
        items = costs(
            self.connection,
            "2026-12-01",
            "2026-12-12",
            plan_monthly_usd=25.0,
            now=self.now,
        )
        self.assertEqual([], list(_schema_validator("CostItem", is_list=True).iter_errors(items)))
        self.assertEqual(items[0]["service"], "supabase/plan")
        self.assertEqual(items[0]["amountUsd"], 25.0)
        self.assertEqual(items[0]["provenance"]["origin"], "estimated")


if __name__ == "__main__":
    unittest.main()
