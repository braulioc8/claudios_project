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
from botocore.stub import Stubber
from jsonschema import Draft202012Validator
import yaml

from backend.connectors.supabase import (
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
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
        self.assertEqual(stored["project_ref"], "abcdefghijklmnop")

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
                                "event_message": "connection authorized: user=admin@example.com database=postgres",
                            },
                            {
                                "timestamp": "2026-12-12T17:50:02Z",
                                "source": "edge_logs",
                                "status_code": 429,
                                "event_message": "POST /rest/v1/orders 429 Too Many Requests (apikey=sb_secret_1234567890abcdef)",
                            },
                        ],
                        "error": None,
                    }),
                ),
                (200, json.dumps({"result": None, "error": "invalid SQL query"})),
            ]
        })

        entries = logs(self.connection, access_token="tok", http_client=http, now=self.now)
        self.assertEqual([], list(_schema_validator("LogEntry", is_list=True).iter_errors(entries)))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["service"], "supabase/api")
        self.assertEqual(entries[0]["level"], "warn")
        self.assertEqual(
            entries[0]["message"],
            "POST /rest/v1/orders 429 Too Many Requests (apikey=[redacted])",
        )
        self.assertEqual(entries[1]["service"], "supabase/database")
        self.assertNotIn("admin@example.com", entries[1]["message"])

        with self.assertRaises(SupabaseApiError):
            logs(self.connection, access_token="tok", http_client=http, now=self.now)

        with self.assertRaises(ValueError):
            logs(self.connection, access_token="tok", http_client=http, lookback_minutes=1500, now=self.now)

    def test_costs_always_marked_estimated_and_validates_contract(self) -> None:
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
