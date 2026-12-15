"""Unit tests for the Firebase connector using simulated HTTP and botocore Stubber."""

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

from backend.connectors.firebase import (
    DynamoDBOAuthStateStore,
    FirebaseApiError,
    FirebaseAuthError,
    GoogleOAuthConfig,
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
    REQUIRED_GOOGLE_SCOPES,
    SecretsManagerTokenStore,
    discover,
    handle_callback,
    list_service_metrics,
    logs,
    mark_connection_error,
    query,
    refresh_access_token,
    start_connect,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
CONFIG = GoogleOAuthConfig(
    client_id="1234567890-example.apps.googleusercontent.com",
    client_secret="GOCSPX-example-client-secret",
    redirect_uri="https://api.example.invalid/connections/firebase/callback",
)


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
        json_body=None,
        timeout_seconds: float = 10.0,
    ) -> tuple[int, str]:
        self.calls.append({
            "method": method,
            "url": url,
            "headers": dict(headers or {}),
            "params": dict(params or {}),
            "data": dict(data or {}),
            "json_body": dict(json_body or {}) if json_body is not None else None,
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


class FirebaseConnectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 13, 18, 0, 0, tzinfo=timezone.utc)
        self.connection = {
            "id": "conn-fb-1",
            "provider": "firebase",
            "name": "mi-app-escolar",
            "externalAccountId": "mi-app-escolar-123",
            "status": "connected",
        }

    def test_oauth_start_and_callback_pkce_uses_firebase_readonly_and_encrypts_tokens(self) -> None:
        state_store = InMemoryOAuthStateStore()
        secret_store = InMemoryTokenSecretStore()

        started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        self.assertEqual([], list(_schema_validator("ConnectStart").iter_errors(started)))
        self.assertEqual(started["kind"], "oauth")

        parsed = urlsplit(started["url"])
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["client_id"], [CONFIG.client_id])
        self.assertEqual(qs["access_type"], ["offline"])
        self.assertEqual(qs["code_challenge_method"], ["S256"])
        scopes = set(qs["scope"][0].split())
        self.assertEqual(scopes, set(REQUIRED_GOOGLE_SCOPES))
        self.assertNotIn("https://www.googleapis.com/auth/cloudplatformprojects.readonly", scopes)

        state = qs["state"][0]
        verifier = state_store._pending[("ws-1", state)]
        expected_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        self.assertEqual(qs["code_challenge"], [expected_challenge])

        http = FakeHttpClient({
            ("POST", "https://oauth2.googleapis.com/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "ya29.secret-google-access-token",
                        "refresh_token": "1//0secret-google-refresh-token",
                        "expires_in": 3599,
                        "token_type": "Bearer",
                        "scope": " ".join(REQUIRED_GOOGLE_SCOPES),
                    }),
                )
            ],
            ("GET", "https://firebase.googleapis.com/v1beta1/projects"): [
                (
                    200,
                    json.dumps({
                        "results": [{"projectId": "deleted-proj", "state": "DELETED"}],
                        "nextPageToken": "page-2",
                    }),
                ),
                (
                    200,
                    json.dumps({
                        "results": [
                            {
                                "projectId": "mi-app-escolar-123",
                                "displayName": "Mi App Escolar",
                                "state": "ACTIVE",
                            }
                        ]
                    }),
                ),
            ],
        })

        # Mismatched redirect_uri fails before touching HTTP or state.
        with self.assertRaises(FirebaseAuthError) as bad_redirect:
            handle_callback(
                workspace="ws-1",
                code="code-1",
                state=state,
                redirect_uri="https://evil.invalid/cb",
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-1",
                now=self.now,
            )
        self.assertEqual(bad_redirect.exception.code, "redirect_uri_mismatch")

        # Cross-workspace state fails before HTTP.
        with self.assertRaises(FirebaseAuthError) as wrong_ws:
            handle_callback(
                workspace="ws-other",
                code="code-1",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-1",
                now=self.now,
            )
        self.assertEqual(wrong_ws.exception.code, "invalid_state")
        self.assertEqual(http.calls, [])

        connection = handle_callback(
            workspace="ws-1",
            code="code-1",
            state=state,
            config=CONFIG,
            state_store=state_store,
            secret_store=secret_store,
            http_client=http,
            connection_id="conn-fb-1",
            now=self.now,
        )
        self.assertEqual([], list(_schema_validator("Connection").iter_errors(connection)))
        self.assertEqual(connection["provider"], "firebase")
        self.assertEqual(connection["externalAccountId"], "mi-app-escolar-123")
        self.assertEqual(connection["name"], "Mi App Escolar")
        self.assertNotIn("ya29.secret-google-access-token", repr(connection))
        self.assertNotIn("1//0secret-google-refresh-token", repr(connection))

        # Replaying state fails; cancelled flow also consumes state cleanly.
        with self.assertRaises(FirebaseAuthError):
            handle_callback(
                workspace="ws-1",
                code="code-1",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-1",
                now=self.now,
            )

        cancelled_start = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        cancelled_state = parse_qs(urlsplit(cancelled_start["url"]).query)["state"][0]
        with self.assertRaises(FirebaseAuthError) as denied:
            handle_callback(
                workspace="ws-1",
                state=cancelled_state,
                error="access_denied",
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-2",
                now=self.now,
            )
        self.assertEqual(denied.exception.code, "access_denied")
        with self.assertRaises(FirebaseAuthError) as replay_cancelled:
            state_store.consume_pending("ws-1", cancelled_state)
        self.assertEqual(replay_cancelled.exception.code, "invalid_state")

    def test_oauth_insufficient_scope_rejected_before_projects_or_storage(self) -> None:
        state_store = InMemoryOAuthStateStore()
        secret_store = InMemoryTokenSecretStore()
        started = start_connect(workspace="ws-1", config=CONFIG, state_store=state_store)
        state = parse_qs(urlsplit(started["url"]).query)["state"][0]
        http = FakeHttpClient({
            ("POST", "https://oauth2.googleapis.com/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "tok-partial",
                        "scope": "https://www.googleapis.com/auth/firebase.readonly",
                    }),
                )
            ]
        })
        with self.assertRaises(FirebaseAuthError) as caught:
            handle_callback(
                workspace="ws-1",
                code="code-partial",
                state=state,
                config=CONFIG,
                state_store=state_store,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-1",
                now=self.now,
            )
        self.assertEqual(caught.exception.code, "insufficient_scope")
        self.assertEqual(len(http.calls), 1)
        with self.assertRaises(FirebaseAuthError):
            secret_store.get_tokens("ws-1", "conn-fb-1")

    def test_dynamodb_state_store_shared_two_instances_and_secrets_manager_stub(self) -> None:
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
            ("POST", "https://oauth2.googleapis.com/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "ya29.ddb-flow",
                        "refresh_token": "1//0ddb-refresh",
                        "scope": " ".join(REQUIRED_GOOGLE_SCOPES),
                    }),
                )
            ],
            ("GET", "https://firebase.googleapis.com/v1beta1/projects"): [
                (
                    200,
                    json.dumps({
                        "results": [{"projectId": "mi-app-escolar-123", "state": "ACTIVE"}]
                    }),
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
                "Key": {"pk": {"S": f"oauth#firebase#ws-1#{state}"}},
                "ConditionExpression": "attribute_exists(#pk) AND #ttl > :now",
                "ExpressionAttributeNames": {"#pk": "pk", "#ttl": "ttl"},
                "ExpressionAttributeValues": {":now": {"N": str(now_epoch)}},
                "ReturnValues": "ALL_OLD",
            }
            stub.add_response(
                "delete_item",
                {"Attributes": {"code_verifier": {"S": "verifier-from-store-a"}}},
                expected_params=delete_params,
            )
            stub.add_client_error(
                "delete_item",
                service_error_code="ConditionalCheckFailedException",
                expected_params=delete_params,
            )

            conn = handle_callback(
                workspace="ws-1",
                code="code-ddb",
                state=state,
                config=CONFIG,
                state_store=store_b,
                secret_store=secret_store,
                http_client=http,
                connection_id="conn-fb-1",
                now=self.now,
            )
            self.assertEqual(conn["status"], "connected")
            self.assertEqual(http.calls[0]["data"]["code_verifier"], "verifier-from-store-a")
            with self.assertRaises(FirebaseAuthError) as replay:
                store_b.consume_pending("ws-1", state)
            self.assertEqual(replay.exception.code, "invalid_state")
            stub.assert_no_pending_responses()

        sm = boto3.client(
            "secretsmanager",
            region_name="us-east-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        sm_store = SecretsManagerTokenStore(sm)
        payload = {"access_token": "tok-1", "refresh_token": "ref-1"}
        secret_str = json.dumps(payload, separators=(",", ":"))
        secret_name = "claudios/firebase/ws-1/conn-fb-1"
        with Stubber(sm) as stub:
            stub.add_client_error(
                "put_secret_value",
                service_error_code="ResourceNotFoundException",
                expected_params={"SecretId": secret_name, "SecretString": secret_str},
            )
            stub.add_response(
                "create_secret",
                {"ARN": "arn:aws:secretsmanager:us-east-2:111122223333:secret:fb-1"},
                expected_params={
                    "Name": secret_name,
                    "SecretString": secret_str,
                    "Description": "Encrypted OAuth tokens for Claudios Firebase connection",
                },
            )
            stub.add_response(
                "get_secret_value",
                {"SecretString": secret_str},
                expected_params={"SecretId": secret_name},
            )
            arn = sm_store.store_tokens("ws-1", "conn-fb-1", payload)
            self.assertIn("secretsmanager", arn)
            self.assertEqual(sm_store.get_tokens("ws-1", "conn-fb-1"), payload)
            stub.assert_no_pending_responses()

    def test_refresh_token_and_7day_expiration_marks_connection_error(self) -> None:
        secret_store = InMemoryTokenSecretStore()
        secret_store.store_tokens(
            "ws-1",
            "conn-fb-1",
            {
                "access_token": "ya29.old",
                "refresh_token": "1//0refresh-initial",
                "scope": " ".join(REQUIRED_GOOGLE_SCOPES),
                "project_id": "mi-app-escolar-123",
            },
        )
        http = FakeHttpClient({
            ("POST", "https://oauth2.googleapis.com/token"): [
                (
                    200,
                    json.dumps({
                        "access_token": "ya29.rotated",
                        "expires_in": 3599,
                    }),
                ),
                (
                    400,
                    json.dumps({"error": "invalid_grant", "error_description": "Token has been expired or revoked."}),
                ),
            ]
        })

        fresh = refresh_access_token(
            workspace="ws-1",
            connection_id="conn-fb-1",
            config=CONFIG,
            secret_store=secret_store,
            http_client=http,
            now=self.now,
        )
        self.assertEqual(fresh, "ya29.rotated")
        stored = secret_store.get_tokens("ws-1", "conn-fb-1")
        self.assertEqual(stored["refresh_token"], "1//0refresh-initial")
        self.assertEqual(stored["project_id"], "mi-app-escolar-123")

        with self.assertRaises(FirebaseAuthError) as expired:
            refresh_access_token(
                workspace="ws-1",
                connection_id="conn-fb-1",
                config=CONFIG,
                secret_store=secret_store,
                http_client=http,
                now=self.now,
            )
        self.assertEqual(expired.exception.code, "token_expired")

        errored = mark_connection_error(self.connection, expired.exception, now=self.now)
        self.assertEqual([], list(_schema_validator("Connection").iter_errors(errored)))
        self.assertEqual(errored["status"], "error")
        self.assertIn("7 días", errored["error"])
        self.assertNotIn("1//0refresh-initial", repr(errored))

    def test_discover_and_list_service_metrics_validate_contract(self) -> None:
        desc_url = "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/metricDescriptors"
        http = FakeHttpClient({
            ("GET", "https://firebase.googleapis.com/v1beta1/projects"): [
                (
                    200,
                    json.dumps({
                        "results": [{"projectId": "mi-app-escolar-123", "state": "ACTIVE"}]
                    }),
                )
            ],
            ("GET", desc_url): [
                (
                    200,
                    json.dumps({
                        "metricDescriptors": [
                            {"type": "firestore.googleapis.com/document/read_count"},
                        ]
                    }),
                ),
                (200, json.dumps({"metricDescriptors": [{"type": "firebasehosting.googleapis.com/storage/total_bytes"}]})),
                (200, "{}"),   # Auth: nothing recent
                (200, "{}"),   # Functions: nothing recent
                (
                    200,
                    json.dumps({
                        "metricDescriptors": [
                            {
                                "type": "firestore.googleapis.com/document/read_count",
                                "metricKind": "DELTA",
                                "unit": "1",
                            },
                            {
                                "type": "firestore.googleapis.com/document/custom_latency",
                                "metricKind": "GAUGE",
                                "unit": "ms",
                                "displayName": "Latencia personalizada",
                            },
                        ]
                    }),
                ),
            ],
            ("GET", "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/timeSeries"): [
                (200, "{}"),   # Auth: no sign-ins
                (200, json.dumps({"timeSeries": [{"metric": {}}]})),   # but it sent SMS weeks ago
                (200, "{}"),   # Functions: never used
                (200, "{}"),
            ],
        })

        services = discover(self.connection, access_token="tok", http_client=http, now=self.now)
        self.assertEqual([], list(_schema_validator("Service", is_list=True).iter_errors(services)))
        self.assertEqual([s["key"] for s in services], ["firebase/firestore", "firebase/hosting", "firebase/auth"])
        self.assertEqual([s["health"] for s in services], ["ok", "ok", "unknown"])
        history = [c for c in http.calls if c["url"].endswith("/timeSeries")]
        self.assertEqual(len(history), 4)
        self.assertEqual((history[0]["params"]["interval.startTime"], history[0]["params"]["view"]),
                         ((self.now - timedelta(days=42)).isoformat().replace("+00:00", "Z"), "HEADERS"))
        self.assertEqual(
            [(c["params"]["activeOnly"], c["params"]["filter"]) for c in http.calls if "activeOnly" in (c["params"] or {})],
            [("true", f'metric.type = starts_with("{prefix}.googleapis.com/")')
             for prefix in ("firestore", "firebasehosting", "identitytoolkit", "cloudfunctions")],
        )

        descriptors = list_service_metrics(
            self.connection,
            "conn-fb-1:firebase/firestore",
            access_token="tok",
            http_client=http,
        )
        self.assertEqual([], list(_schema_validator("MetricDescriptor", is_list=True).iter_errors(descriptors)))
        self.assertEqual(
            [(d["ref"]["metric"], d["curated"]) for d in descriptors],
            [
                ("firestore.googleapis.com/document/read_count", True),
                ("firestore.googleapis.com/document/custom_latency", False),
            ],
        )

    def test_discover_skips_a_product_whose_history_google_forbids(self) -> None:
        desc_url = "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/metricDescriptors"
        http = FakeHttpClient({
            ("GET", "https://firebase.googleapis.com/v1beta1/projects"): [
                (200, json.dumps({"results": [{"projectId": "mi-app-escolar-123", "state": "ACTIVE"}]})),
            ],
            ("GET", desc_url): [
                (200, json.dumps({"metricDescriptors": [{"type": "firestore.googleapis.com/document/read_count"}]})),
                (200, "{}"),   # Hosting: nothing recent
                (200, "{}"),   # Auth: nothing recent
                (200, "{}"),   # Functions: nothing recent
            ],
            ("GET", "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/timeSeries"): [
                (403, "{}"), (403, "{}"),   # Hosting was never set up: Google forbids its history
                (200, "{}"), (200, "{}"),   # Auth: never used
                (200, "{}"), (200, "{}"),   # Functions: never used
            ],
        })

        services = discover(self.connection, access_token="tok", http_client=http, now=self.now)
        self.assertEqual([s["key"] for s in services], ["firebase/firestore"])

    def test_discover_still_fails_when_the_projects_list_is_forbidden(self) -> None:
        http = FakeHttpClient({("GET", "https://firebase.googleapis.com/v1beta1/projects"): [(403, "{}")]})
        with self.assertRaises(FirebaseApiError):
            discover(self.connection, access_token="tok", http_client=http, now=self.now)

    def test_query_sorts_reverse_timeseries_chronologically_and_paginates(self) -> None:
        ts_url = "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/timeSeries"
        http = FakeHttpClient({
            ("GET", ts_url): [
                (
                    200,
                    json.dumps({
                        "timeSeries": [
                            {
                                "metric": {"type": "firestore.googleapis.com/document/read_count"},
                                "points": [
                                    {"interval": {"endTime": "2026-12-13T18:00:00Z"}, "value": {"int64Value": "42"}},
                                    {"interval": {"endTime": "2026-12-13T17:55:00Z"}, "value": {"int64Value": "18"}},
                                ],
                            }
                        ],
                        "nextPageToken": "ts-page-2",
                    }),
                ),
                (
                    200,
                    json.dumps({
                        "timeSeries": [
                            {
                                "metric": {"type": "firestore.googleapis.com/document/read_count"},
                                "points": [
                                    {"interval": {"endTime": "2026-12-13T17:50:00Z"}, "value": {"doubleValue": 7.5}},
                                ],
                            }
                        ]
                    }),
                ),
                (200, json.dumps({"timeSeries": [{"points": [{"interval": {}, "value": {"doubleValue": 1}}]}]})),
            ]
        })

        series = query(
            [
                {
                    "connectionId": "conn-fb-1",
                    "service": "firebase/firestore",
                    "metric": "firestore.googleapis.com/document/read_count",
                    "stat": "Sum",
                }
            ],
            self.now - timedelta(minutes=15),
            self.now,
            connections={"conn-fb-1": self.connection},
            token_provider=lambda _conn: "tok",
            http_client=http,
            now=self.now,
        )
        self.assertEqual([], list(_schema_validator("Series", is_list=True).iter_errors(series)))
        self.assertEqual(http.calls[0]["params"]["view"], "FULL")
        self.assertEqual(http.calls[0]["params"]["aggregation.perSeriesAligner"], "ALIGN_SUM")
        self.assertEqual(http.calls[1]["params"]["pageToken"], "ts-page-2")
        # Cloud Monitoring reverse order must be sorted chronologically ascending.
        self.assertEqual(
            series[0]["points"],
            [
                {"t": "2026-12-13T17:50:00Z", "v": 7.5},
                {"t": "2026-12-13T17:55:00Z", "v": 18.0},
                {"t": "2026-12-13T18:00:00Z", "v": 42.0},
            ],
        )

        with self.assertRaises(FirebaseApiError) as malformed:
            query(
                [
                    {
                        "connectionId": "conn-fb-1",
                        "service": "firebase/firestore",
                        "metric": "firestore.googleapis.com/document/read_count",
                        "stat": "Sum",
                    }
                ],
                self.now - timedelta(minutes=15),
                self.now,
                connections={"conn-fb-1": self.connection},
                token_provider=lambda _conn: "tok",
                http_client=http,
                now=self.now,
            )
        self.assertEqual(malformed.exception.code, "malformed_payload")

    def _query_one(self, service: str, metric: str, stat: str, series: dict) -> tuple[dict, FakeHttpClient]:
        http = FakeHttpClient({
            ("GET", "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/timeSeries"): [
                (200, json.dumps({"timeSeries": [series]})),
            ]
        })
        ref = {"connectionId": "conn-fb-1", "service": service, "metric": metric, "stat": stat}
        result = query([ref], self.now - timedelta(minutes=15), self.now, connections={"conn-fb-1": self.connection},
                       token_provider=lambda _conn: "tok", http_client=http, now=self.now)
        return result[0], http

    def test_function_duration_is_converted_from_nanoseconds(self) -> None:
        points = [{"interval": {"endTime": "2026-12-13T18:00:00Z"}, "value": {"doubleValue": 250_000_000}}]
        for extra in ({}, {"unit": "ns"}):   # with and without the unit in Google's answer
            with self.subTest(extra=extra):
                series, http = self._query_one("firebase/functions", "cloudfunctions.googleapis.com/function/execution_times",
                                               "p95", {"points": points, **extra})
                self.assertEqual(series["unit"], "Milliseconds")
                self.assertAlmostEqual(series["points"][0]["v"], 250.0)
                self.assertEqual(http.calls[0]["params"]["aggregation.perSeriesAligner"], "ALIGN_PERCENTILE_95")

    def test_a_sample_count_is_not_converted(self) -> None:
        points = [{"interval": {"endTime": "2026-12-13T18:00:00Z"}, "value": {"int64Value": "12"}}]
        series, _ = self._query_one("firebase/functions", "cloudfunctions.googleapis.com/function/execution_times",
                                    "SampleCount", {"points": points, "unit": "ns"})
        self.assertEqual((series["unit"], series["points"][0]["v"]), ("Count", 12.0))

    def test_a_metric_outside_the_catalogue_keeps_the_unit_google_declares(self) -> None:
        points = [{"interval": {"endTime": "2026-12-13T18:00:00Z"}, "value": {"doubleValue": 0.5}}]
        series, _ = self._query_one("firebase/firestore", "firestore.googleapis.com/api/request_latencies", "p95",
                                    {"points": points, "unit": "s"})
        self.assertEqual((series["unit"], series["points"][0]["v"]), ("Seconds", 0.5))

    def test_p90_is_rejected_because_google_does_not_offer_it(self) -> None:
        with self.assertRaises(ValueError):
            self._query_one("firebase/firestore", "firestore.googleapis.com/api/request_latencies", "p90", {})

    def test_distributions_are_offered_as_p95(self) -> None:
        http = FakeHttpClient({
            ("GET", "https://monitoring.googleapis.com/v3/projects/mi-app-escolar-123/metricDescriptors"): [
                (200, json.dumps({"metricDescriptors": [{"type": "firestore.googleapis.com/api/request_latencies",
                                                         "metricKind": "DELTA", "valueType": "DISTRIBUTION", "unit": "s"}]})),
            ]
        })
        found = list_service_metrics(self.connection, "conn-fb-1:firebase/firestore", access_token="tok", http_client=http)
        self.assertEqual((found[0]["ref"]["stat"], found[0]["unit"]), ("p95", "Seconds"))

    def test_firestore_audit_logs_are_found_and_named(self) -> None:
        audit = {"timestamp": "2026-12-13T17:52:00Z", "severity": "ERROR", "resource": {"type": "audited_resource"},
                 "logName": "projects/mi-app-escolar-123/logs/cloudaudit.googleapis.com%2Factivity",
                 "protoPayload": {"serviceName": "firestore.googleapis.com", "methodName": "CreateIndex"}}
        http = FakeHttpClient({("POST", "https://logging.googleapis.com/v2/entries:list"): [
            (200, json.dumps({"entries": [audit]}))] * 2})
        for service in ("firebase/firestore", None):
            found = logs(self.connection, access_token="tok", http_client=http, service=service, now=self.now)
            self.assertEqual([entry["service"] for entry in found], ["firebase/firestore"])
        self.assertIn(' AND (protoPayload.serviceName="firestore.googleapis.com" OR resource.type=',
                      http.calls[0]["json_body"]["filter"])

    def test_logs_follows_empty_pages_with_next_page_token_and_redacts_secrets(self) -> None:
        logs_url = "https://logging.googleapis.com/v2/entries:list"
        http = FakeHttpClient({
            ("POST", logs_url): [
                (200, json.dumps({"entries": [], "nextPageToken": "page-2"})),
                (
                    200,
                    json.dumps({
                        "entries": [
                            {
                                "timestamp": "2026-12-13T17:52:00Z",
                                "severity": "ERROR",
                                "logName": "projects/mi-app-escolar-123/logs/cloudfunctions.googleapis.com%2Fcloud-functions",
                                "resource": {"type": "cloud_function"},
                                "textPayload": "Failed webhook call for admin@example.com with AIzaSyExampleFakeKey1234567890abcdefghi",
                            },
                            {
                                "timestamp": "2026-12-13T17:50:00Z",
                                "severity": "WARNING",
                                "resource": {"type": "firestore.googleapis.com/Database"},
                                "jsonPayload": {
                                    "message": "Slow query retry using token=ya29.ExampleFakeOAuthToken1234567890abcdef"
                                },
                            },
                        ]
                    }),
                ),
                (403, "{}"),
                (429, "{}"),
                (200, "{bad json"),
            ]
        })

        entries = logs(self.connection, access_token="tok", http_client=http, now=self.now)
        self.assertEqual([], list(_schema_validator("LogEntry", is_list=True).iter_errors(entries)))
        self.assertEqual(len(entries), 2)
        self.assertEqual(http.calls[0]["json_body"]["resourceNames"], ["projects/mi-app-escolar-123"])
        self.assertEqual(http.calls[1]["json_body"]["pageToken"], "page-2")
        self.assertEqual(entries[0]["service"], "firebase/functions")
        self.assertEqual(entries[0]["level"], "error")
        self.assertNotIn("admin@example.com", entries[0]["message"])
        self.assertNotIn("AIzaSy", entries[0]["message"])
        self.assertEqual(entries[1]["service"], "firebase/firestore")
        self.assertEqual(entries[1]["level"], "warn")
        self.assertNotIn("ya29.Example", entries[1]["message"])

        for expected_code in ("forbidden", "rate_limited", "malformed_payload"):
            with self.assertRaises(FirebaseApiError) as err:
                logs(self.connection, access_token="tok", http_client=http, now=self.now)
            self.assertEqual(err.exception.code, expected_code)


if __name__ == "__main__":
    unittest.main()
