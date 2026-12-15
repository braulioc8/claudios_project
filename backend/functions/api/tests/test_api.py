import json
import pathlib
import unittest
from unittest import mock
from urllib.parse import quote

import boto3
from botocore.stub import Stubber
from jsonschema import Draft202012Validator
import yaml

from backend.functions.api.app import App, fixture
from backend.functions.api.handler import (
    _lambda_invoke_config,
    _simulation_dynamo_config,
    _aws_client_config,
    _bedrock_client_config,
    _quota_client_config,
    _store_client_config,
    respond,
)
from backend.functions.api.store import DynamoStore, MemoryStore
from backend.functions.chaos.simulator import (
    SimulationConfigurationError,
    SimulationCoolingDown,
    SimulationStartError,
)

ROOT = pathlib.Path(__file__).resolve().parents[4]
OPENAPI = yaml.safe_load((ROOT / "contract" / "openapi.yaml").read_text(encoding="utf-8"))
SCHEMAS = OPENAPI["components"]["schemas"]
KEY = "team-key"
RULE = {k: v for k, v in fixture("alert-rules")[0].items() if k != "id"}


def check(name, value, many=False):
    item = {"$ref": f"#/components/schemas/{name}"}
    schema = {"type": "array", "items": item} if many else item
    Draft202012Validator({**schema, "components": {"schemas": SCHEMAS}}).validate(value)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.app = App(MemoryStore(), KEY)

    def call(self, method, path, body=None, key=None, query=None, context=None):
        answer = respond(self.app, {
            "rawPath": path, "queryStringParameters": query,
            "headers": {"x-claudios-key": key} if key else {},
            "requestContext": {"http": {"method": method}},
            "body": json.dumps(body) if body is not None else None,
        }, context)
        return answer["statusCode"], json.loads(answer["body"]) if "body" in answer else None

    def test_openapi_requires_team_key_on_writes_and_keeps_read_key_optional(self):
        parameters = OPENAPI["components"]["parameters"]

        def referenced_parameters(operation):
            return {
                parameter["$ref"].rsplit("/", 1)[1]: parameters[parameter["$ref"].rsplit("/", 1)[1]]
                for parameter in operation.get("parameters", [])
                if "$ref" in parameter
            }

        protected_writes = (
            ("/connections/{provider}/start", "post"), ("/connections/aws", "post"),
            ("/connections/{connectionId}", "delete"), ("/dashboard", "put"),
            ("/alert-rules", "post"), ("/alert-rules/{ruleId}", "put"),
            ("/alert-rules/{ruleId}", "delete"), ("/simulate", "post"),
        )
        for path, method in protected_writes:
            with self.subTest(path=path, method=method):
                operation = OPENAPI["paths"][path][method]
                refs = referenced_parameters(operation)
                self.assertIn("RequiredTeamKeyHeader", refs)
                self.assertEqual(refs["RequiredTeamKeyHeader"]["name"], "x-claudios-key")
                self.assertEqual(refs["RequiredTeamKeyHeader"]["in"], "header")
                self.assertIs(refs["RequiredTeamKeyHeader"]["required"], True)
                self.assertIn("401", operation["responses"])

        optional_reads = (("/connections", "get"), ("/services", "get"),
                          ("/services/{serviceId}/metrics", "get"), ("/metrics/query", "post"),
                          ("/costs", "get"), ("/logs", "get"), ("/dashboard", "get"),
                          ("/alert-rules", "get"), ("/alerts", "get"), ("/copilot", "post"))
        for path, method in optional_reads:
            with self.subTest(path=path, method=method):
                operation = OPENAPI["paths"][path][method]
                refs = referenced_parameters(operation)
                self.assertIn("TeamKeyHeader", refs)
                self.assertEqual(refs["TeamKeyHeader"]["name"], "x-claudios-key")
                self.assertEqual(refs["TeamKeyHeader"]["in"], "header")
                self.assertIs(refs["TeamKeyHeader"]["required"], False)
                self.assertNotIn("RequiredTeamKeyHeader", refs)

    def test_reads_follow_the_contract(self):
        for path, schema, query in (
            ("/connections", "Connection", None), ("/services", "Service", None),
            ("/costs", "CostItem", {"from": "2026-12-01", "to": "2026-12-13"}), ("/logs", "LogEntry", None),
            ("/alerts", "AlertEvent", None), ("/alert-rules", "AlertRule", None),
        ):
            with self.subTest(path):
                status, body = self.call("GET", path, query=query)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                check(schema, body, many=True)
        self.assertTrue(self.call("GET", "/connections")[1][0]["name"].startswith("Demo — "))
        check("Dashboard", self.call("GET", "/dashboard")[1])

    def test_service_metrics_accept_an_encoded_or_decoded_id(self):
        service_id = "conn-aws-1:AWS/Lambda:us-east-2"
        for path in (service_id, quote(service_id, safe="")):
            status, body = self.call("GET", f"/services/{path}/metrics")
            self.assertEqual(status, 200)
            self.assertTrue(body)
            check("MetricDescriptor", body, many=True)
        self.assertEqual(self.call("GET", "/services/nope/metrics")[0], 404)

    def test_filters(self):
        services = self.call("GET", "/services", query={"connectionId": "conn-aws-1"})[1]
        self.assertEqual({s["connectionId"] for s in services}, {"conn-aws-1"})
        self.assertEqual(len(self.call("GET", "/logs", query={"limit": "1"})[1]), 1)
        self.assertEqual({a["state"] for a in self.call("GET", "/alerts", query={"state": "firing"})[1]}, {"firing"})
        for limit in ("0", "501", "x", "²"):
            self.assertEqual(self.call("GET", "/logs", query={"limit": limit})[0], 400)
        self.assertEqual(self.call("GET", "/costs")[0], 400)

    def test_logs_reject_unknown_levels_before_fixture_or_private_account_fallback(self):
        private_accounts = mock.Mock()
        private_accounts.connections.return_value = [{"id": "sb-1", "provider": "supabase"}]

        for level in ("error", "warn", "info"):
            self.app = App(MemoryStore(), KEY)
            with self.subTest(accepted_level=level):
                status, entries = self.call("GET", "/logs", query={"level": level})
                self.assertEqual(status, 200)
                self.assertTrue(entries)
                self.assertTrue(all(entry["level"] == level for entry in entries))

        for accounts in (None, private_accounts):
            self.app = App(MemoryStore(), KEY, accounts)
            with self.subTest(has_private_account=accounts is not None):
                status, body = self.call("GET", "/logs", query={"level": "debug"})
                self.assertEqual(status, 400)
                self.assertEqual(body["code"], "invalid_request")
        private_accounts.logs.assert_not_called()

    def test_persisted_alert_events_replace_fixtures_and_are_newest_first(self):
        older = {"id": "event-old", "ruleId": "rule-1", "state": "resolved", "value": 0,
                 "threshold": 5, "at": "2026-12-12T17:00:00Z", "message": "Resuelta.",
                 "notificationStatus": "failed"}
        newer = {"id": "event-new", "ruleId": "rule-1", "state": "firing", "value": 6,
                 "threshold": 5, "at": "2026-12-12T18:00:00Z", "message": "Activa.",
                 "notificationStatus": "pending"}
        self.app._store.put("alert-event#2026-12-12T17:00:00Z#event-old", older)
        self.app._store.put("alert-event#2026-12-12T18:00:00Z#event-new", newer)
        status, events = self.call("GET", "/alerts")
        self.assertEqual(status, 200)
        self.assertEqual(events, [newer, older])
        self.assertEqual(self.call("GET", "/alerts", query={"state": "firing"})[1], [newer])

    def test_public_alerts_redact_sensitive_text_from_legacy_events_and_rules(self):
        event = {"id": "event-secret", "ruleId": "rule-secret", "state": "firing", "value": 6,
                 "threshold": 5, "at": "2026-12-12T18:00:00Z", "message": "Contact alice@example.com"}
        rule = {**RULE, "id": "rule-secret", "name": "Credential token=sample-value", "notify": ["alice@example.com"]}
        self.app._store.put("alert-event#2026-12-12T18:00:00Z#event-secret", event)
        self.app._store.put("rule#rule-secret", rule)
        self.assertEqual(self.call("GET", "/alerts")[1][0]["message"], "Contact [redacted]")
        self.assertEqual(self.call("GET", "/alerts")[1][0]["notificationStatus"], "unknown")
        public_rule = self.call("GET", "/alert-rules")[1][0]
        self.assertEqual(public_rule["name"], "Credential token=[redacted]")
        self.assertEqual(public_rule["notify"], [])

    def test_connected_accounts_never_mix_fixture_alerts(self):
        class ConnectedAccounts:
            def connections(self):
                return [{"id": "aws-demo", "provider": "aws", "status": "connected"}]

        self.app = App(MemoryStore(), KEY, ConnectedAccounts())
        status, events = self.call("GET", "/alerts")
        self.assertEqual((status, events), (200, []))

    def test_public_cost_alerts_are_filtered_by_connection(self):
        class MixedAccounts:
            def connections(self):
                return [{"id": "aws-1", "provider": "aws", "status": "connected"},
                        {"id": "supabase-1", "provider": "supabase", "status": "connected"}]

        self.app = App(MemoryStore(), KEY, MixedAccounts(), public_aws_connection_id="aws-1")
        for event_id, connection_id in (("cost-aws", "aws-1"), ("cost-private", "supabase-1")):
            self.app._store.put(f"alert-event#2026-12-14T00:00:00Z#{event_id}", {
                "id": event_id, "ruleId": f"rule-{event_id}", "state": "firing", "value": 10,
                "threshold": 5, "at": "2026-12-14T00:00:00Z", "message": "Cost changed.",
                "_visibilityConnectionId": connection_id,
            })
        status, events = self.call("GET", "/alerts")
        self.assertEqual(status, 200)
        self.assertEqual([event["id"] for event in events], ["cost-aws"])

    def test_public_reads_are_limited_to_aws_connections_and_team_key_unlocks_other_providers(self):
        aws_ref = {"connectionId": "aws-1", "service": "AWS/Lambda", "metric": "Errors",
                   "dimensions": {"FunctionName": "claudios-demo-chaos"}, "stat": "Sum", "region": "us-east-2"}
        firebase_ref = {"connectionId": "firebase-1", "service": "firebase/project", "metric": "errors",
                        "stat": "Sum", "region": "us-central1"}
        supabase_ref = {"connectionId": "supabase-1", "service": "supabase/project", "metric": "cpu",
                        "stat": "Average"}

        class MixedAccounts:
            def __init__(self):
                self.items = [
                    {"id": "aws-1", "provider": "aws", "status": "connected", "internalSecret": "private"},
                    {"id": "aws-2", "provider": "aws", "status": "connected"},
                    {"id": "firebase-1", "provider": "firebase", "status": "connected"},
                    {"id": "supabase-1", "provider": "supabase", "status": "connected"},
                ]
                self.calls = []

            def connections(self):
                return self.items

            def services(self, connections):
                self.calls.append(("services", [item["id"] for item in connections]))
                return [{"connectionId": item["id"], "provider": item["provider"]} for item in connections]

            def service_metrics(self, connection, service_id):
                self.calls.append(("service_metrics", connection["id"]))
                return [
                    {"ref": aws_ref, "label": "Errors", "unit": "Count", "curated": True,
                     "description": "Error count", "internalSecret": "private"},
                    {"ref": {**aws_ref, "dimensions": {"OwnerEmail": "owner@example.test"}},
                     "label": "Private dimension", "unit": "Count", "curated": False},
                    {"ref": {**aws_ref, "metric": "owner@example.test"},
                     "label": "Private metric name", "unit": "Count", "curated": False},
                ]

            def costs(self, connections, first, last):
                self.calls.append(("costs", [item["id"] for item in connections]))
                return []

            def logs(self, connections, **kwargs):
                self.calls.append(("logs", [item["id"] for item in connections]))
                return []

            def query(self, connections, refs, start, end, period):
                self.calls.append(("query", [item["id"] for item in connections]))
                return [{"ref": ref, "label": "Errors", "unit": "Count", "periodSeconds": period,
                         "points": [], "provenance": {"origin": "real", "fetchedAt": "2026-12-14T00:00:00Z"},
                         "internalSecret": "private"} for ref in refs]

        store = MemoryStore()
        accounts = MixedAccounts()
        aws_rule = {**RULE, "id": "rule-aws", "name": "AWS error rule",
                    "target": {"kind": "metric", "ref": aws_ref}}
        firebase_rule = {**RULE, "id": "rule-firebase", "name": "Firebase error rule",
                         "target": {"kind": "metric", "ref": firebase_ref}}
        store.put("rule#rule-aws", aws_rule)
        store.put("rule#rule-firebase", firebase_rule)
        # This rule was later changed to AWS, but historical events retain their original scope.
        changed_rule = {**firebase_rule, "target": {"kind": "metric", "ref": aws_ref}}
        store.put("rule#rule-changed", {**changed_rule, "id": "rule-changed"})
        store.put("rule#rule-aws", {**aws_rule, "internalSecret": "private"})
        store.put("alert-event#2026-12-14T00:00:00Z#event-aws", {
            "id": "event-aws", "ruleId": "rule-aws", "state": "firing", "value": 1,
            "threshold": 0, "at": "2026-12-14T00:00:00Z", "message": "AWS event",
            "_visibilityConnectionId": "aws-1", "internalSecret": "private"})
        store.put("alert-event#2026-12-14T00:01:00Z#event-firebase", {
            "id": "event-firebase", "ruleId": "rule-firebase", "state": "firing", "value": 1,
            "threshold": 0, "at": "2026-12-14T00:01:00Z", "message": "Firebase event",
            "_visibilityConnectionId": "firebase-1"})
        store.put("alert-event#2026-12-14T00:02:00Z#event-changed", {
            "id": "event-changed", "ruleId": "rule-changed", "state": "firing", "value": 1,
            "threshold": 0, "at": "2026-12-14T00:02:00Z", "message": "Previously Firebase",
            "_visibilityConnectionId": "firebase-1"})
        store.put("alert-event#2026-12-14T00:03:00Z#event-legacy", {
            "id": "event-legacy", "ruleId": "rule-aws", "state": "firing", "value": 1,
            "threshold": 0, "at": "2026-12-14T00:03:00Z", "message": "Legacy without scope"})
        store.put("alert-event#2026-12-14T00:04:00Z#event-orphan", {
            "id": "event-orphan", "ruleId": "deleted-rule", "state": "firing", "value": 1,
            "threshold": 0, "at": "2026-12-14T00:04:00Z", "message": "AWS event after rule deletion",
            "_visibilityConnectionId": "aws-1"})
        store.put("dashboard", {"widgets": [
            {"id": "aws-widget", "title": "AWS", "kind": "metric", "refs": [aws_ref]},
            {"id": "other-aws-widget", "title": "Other AWS", "kind": "metric", "refs": [{**aws_ref, "connectionId": "aws-2"}]},
            {"id": "firebase-widget", "title": "Firebase", "kind": "metric", "refs": [firebase_ref]},
            {"id": "unscoped-widget", "title": "Internal name", "kind": "alerts"},
            {"id": "cost-widget", "title": "Monthly AWS costs", "kind": "cost"},
            {"id": "logs-widget", "title": "Recent AWS logs", "kind": "logs", "refs": []},
            {"id": "sensitive-widget", "title": "Private AWS metric", "kind": "metric",
             "refs": [{**aws_ref, "dimensions": {"OwnerEmail": "owner@example.test"}}]},
            {"id": "extra-fields-widget", "title": "AWS", "kind": "metric", "refs": [{**aws_ref,
                "privateMetadata": "private"}], "secret": "private"},
        ]})
        self.app = App(store, KEY, accounts, public_aws_connection_id="aws-1")

        self.assertEqual([item["id"] for item in self.call("GET", "/connections")[1]], ["aws-1"])
        self.assertEqual({item["connectionId"] for item in self.call("GET", "/services")[1]}, {"aws-1"})
        self.assertEqual(self.call("GET", "/services/firebase-1:firebase/project/metrics")[0], 401)
        self.assertEqual(self.call("GET", "/logs", query={"service": "supabase/database"})[0], 401)
        self.assertEqual(self.call("GET", "/logs", query={"service": "firebase/functions"})[0], 401)
        self.assertEqual(self.call("GET", "/logs", query={"service": "AWS/Lambda"})[0], 200)
        self.assertIn(("logs", ["aws-1"]), accounts.calls)
        aws_descriptors = self.call("GET", "/services/aws-1:AWS/Lambda/metrics")[1]
        self.assertEqual(len(aws_descriptors), 1)
        self.assertNotIn("internalSecret", aws_descriptors[0])
        self.assertEqual(aws_descriptors[0]["ref"], aws_ref)
        self.assertEqual(self.call("GET", "/services", query={"connectionId": "aws-2"})[0], 401)
        self.assertEqual(self.call("GET", "/services", query={"connectionId": "firebase-1"})[0], 401)
        self.assertEqual(self.call("GET", "/costs", query={"from": "2026-12-01", "to": "2026-12-14",
                                                              "connectionId": "firebase-1"})[0], 401)
        self.assertEqual(self.call("GET", "/logs", query={"connectionId": "aws-2"})[0], 401)
        self.call("GET", "/costs", query={"from": "2026-12-01", "to": "2026-12-14"})
        self.call("GET", "/logs")
        self.assertEqual(self.call("GET", "/dashboard")[1]["widgets"], [
            {"id": "aws-widget", "title": "AWS", "kind": "metric", "refs": [aws_ref]},
            {"id": "unscoped-widget", "title": "Internal name", "kind": "alerts"},
            {"id": "cost-widget", "title": "Monthly AWS costs", "kind": "cost"},
            {"id": "logs-widget", "title": "Recent AWS logs", "kind": "logs"},
            {"id": "extra-fields-widget", "title": "AWS", "kind": "metric", "refs": [aws_ref]},
        ])
        public_rules = self.call("GET", "/alert-rules")[1]
        self.assertEqual({rule["id"] for rule in public_rules}, {"rule-aws", "rule-changed"})
        self.assertEqual(public_rules[0]["notify"], [])
        public_events = self.call("GET", "/alerts")[1]
        self.assertEqual([event["id"] for event in public_events], ["event-orphan", "event-aws"])
        self.assertNotIn("_visibilityConnectionId", public_events[0])
        self.assertNotIn("internalSecret", public_events[0])
        self.assertNotIn("internalSecret", public_rules[0])
        self.assertNotIn("privateMetadata", self.call("GET", "/dashboard")[1]["widgets"][4]["refs"][0])

        base_query = {"from": "2026-12-13T00:00:00Z", "to": "2026-12-13T01:00:00Z"}
        aws_query_status, public_series = self.call("POST", "/metrics/query", {**base_query, "refs": [aws_ref]})
        self.assertEqual(aws_query_status, 200)
        self.assertEqual(public_series[0]["ref"], aws_ref)
        self.assertNotIn("internalSecret", public_series[0])
        self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [firebase_ref]})[0], 401)
        second_aws_ref = {**aws_ref, "connectionId": "aws-2"}
        self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [second_aws_ref]})[0], 401)
        sensitive_ref = {**aws_ref, "dimensions": {"OwnerEmail": "owner@example.test"}}
        self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [sensitive_ref]})[0], 401)
        for field, value in (("service", "owner@example.test"), ("metric", "owner@example.test"),
                             ("region", "123456789012")):
            with self.subTest(sensitive_metric_field=field):
                unsafe_ref = {**aws_ref, field: value}
                self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [unsafe_ref]})[0], 401)
        self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [supabase_ref]}, KEY)[0], 200)
        self.assertEqual(accounts.calls.count(("query", ["aws-1"])), 1)
        self.assertEqual(accounts.calls.count(("query", ["aws-1", "aws-2", "firebase-1", "supabase-1"])), 1)

        self.assertEqual({item["provider"] for item in self.call("GET", "/connections", key=KEY)[1]},
                         {"aws", "firebase", "supabase"})

        # Naming a connection in the deployment shows it without the key, except for its logs.
        self.app = App(store, KEY, accounts, public_aws_connection_id="aws-1", public_connection_ids="firebase-1, aws-2")
        accounts.calls.clear()
        self.assertEqual([item["id"] for item in self.call("GET", "/connections")[1]], ["aws-1", "firebase-1"])
        self.assertEqual({item["connectionId"] for item in self.call("GET", "/services")[1]}, {"aws-1", "firebase-1"})
        self.assertEqual(self.call("GET", "/services/firebase-1:firebase/project/metrics")[0], 200)
        self.assertEqual(self.call("POST", "/metrics/query", {**base_query, "refs": [firebase_ref]})[0], 200)
        self.assertIn("firebase-widget", [widget["id"] for widget in self.call("GET", "/dashboard")[1]["widgets"]])
        self.assertIn("rule-firebase", {rule["id"] for rule in self.call("GET", "/alert-rules")[1]})
        self.assertIn("event-firebase", {event["id"] for event in self.call("GET", "/alerts")[1]})
        self.assertEqual(self.call("GET", "/logs")[0], 200)
        self.assertEqual([call for call in accounts.calls if call[0] == "logs"], [("logs", ["aws-1"])])
        for query in ({"connectionId": "firebase-1"}, {"service": "firebase/functions"}):
            self.assertEqual(self.call("GET", "/logs", query=query)[0], 401)
        self.assertEqual(self.call("GET", "/logs", query={"connectionId": "firebase-1"}, key=KEY)[0], 200)
        self.assertEqual(self.call("DELETE", "/connections/firebase-1")[0], 401)
        for private in ("aws-2", "supabase-1"):
            self.assertEqual(self.call("GET", "/services", query={"connectionId": private})[0], 401)

    def test_connected_accounts_are_not_public_without_an_explicit_aws_allowlist(self):
        class ConnectedAccounts:
            def connections(self):
                return [{"id": "aws-1", "provider": "aws", "status": "connected"}]

            def services(self, connections):
                return [{"connectionId": connection["id"]} for connection in connections]

        self.app = App(MemoryStore(), KEY, ConnectedAccounts())
        self.assertEqual(self.call("GET", "/connections")[1], [])
        self.assertEqual(self.call("GET", "/services")[1], [])

        self.app._store.put("rule#private", {**RULE, "id": "private",
                                               "target": {"kind": "metric", "ref": {"connectionId": "aws-1"}}})
        self.app._store.put("alert-event#private", {
            "id": "private-event", "ruleId": "private", "state": "firing", "value": 4,
            "threshold": 3, "at": "2026-12-14T00:00:00Z", "message": "Private stale event",
            "_visibilityConnectionId": "aws-1"})
        self.assertEqual(self.call("GET", "/alert-rules")[1], [])
        self.assertEqual(self.call("GET", "/alerts")[1], [])
        assistant = mock.Mock()
        self.app._copilot = assistant
        status, body = self.call("POST", "/copilot", {"question": "what happened?"})
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")
        assistant.answer.assert_not_called()

    def test_public_copilot_cannot_query_a_private_provider(self):
        private_ref = {"connectionId": "firebase-1", "service": "firebase/project", "metric": "errors",
                       "stat": "Sum", "region": "us-central1"}

        class MixedAccounts:
            def connections(self):
                return [{"id": "aws-1", "provider": "aws"}, {"id": "firebase-1", "provider": "firebase"}]

        def answer(_body, *, query, **_kwargs):
            return query({"refs": [private_ref], "from": "2026-12-13T00:00:00Z", "to": "2026-12-13T01:00:00Z"})

        assistant = mock.Mock()
        assistant.answer.side_effect = answer
        self.app = App(MemoryStore(), KEY, MixedAccounts(), copilot=assistant)
        status, body = self.call("POST", "/copilot", {"question": "status?"})
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")

    def test_public_logs_do_not_reveal_private_provider_presence(self):
        class ConnectedAccounts:
            def __init__(self, connections):
                self.items = connections

            def connections(self):
                return self.items

            def logs(self, connections, **_kwargs):
                return []

        aws = {"id": "aws-1", "provider": "aws", "status": "connected"}
        supabase = {"id": "sb-1", "provider": "supabase", "status": "connected"}
        answers = []
        for connections in ([aws], [aws, supabase]):
            self.app = App(MemoryStore(), KEY, ConnectedAccounts(connections), public_aws_connection_id="aws-1")
            answers.append(self.call("GET", "/logs", query={"service": "supabase/database"}))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0][0], 401)

        for connections in ([], [supabase]):
            self.app = App(MemoryStore(), KEY, ConnectedAccounts(connections))
            for service in ("AWS/Lambda", "supabase/database"):
                with self.subTest(connections=len(connections), service=service):
                    self.assertEqual(self.call("GET", "/logs", query={"service": service})[0], 401)

        self.app = App(MemoryStore(), KEY, ConnectedAccounts([aws]))
        self.assertEqual(self.call("GET", "/logs", query={"service": "AWS/Lambda"})[0], 401)

    def test_public_copilot_rejects_sensitive_metric_dimensions(self):
        sensitive_ref = {"connectionId": "aws-1", "service": "AWS/Lambda", "metric": "Errors",
                         "dimensions": {"OwnerEmail": "owner@example.test"}, "stat": "Sum", "region": "us-east-2"}

        class ConnectedAccounts:
            def connections(self):
                return [{"id": "aws-1", "provider": "aws"}]

        def answer(_body, *, query, **_kwargs):
            return query({"refs": [sensitive_ref], "from": "2026-12-13T00:00:00Z", "to": "2026-12-13T01:00:00Z"})

        assistant = mock.Mock()
        assistant.answer.side_effect = answer
        self.app = App(MemoryStore(), KEY, ConnectedAccounts(), copilot=assistant, public_aws_connection_id="aws-1")
        status, body = self.call("POST", "/copilot", {"question": "status?"})
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")

    def test_metric_query_returns_only_what_was_asked(self):
        ref = fixture("metrics-query")[0]["ref"]
        query = {"refs": [ref], "from": "2026-12-12T00:00:00Z", "to": "2026-12-12T01:00:00Z"}
        status, body = self.call("POST", "/metrics/query", query)
        self.assertEqual((status, [s["ref"] for s in body]), (200, [ref]))
        check("Series", body, many=True)
        self.assertEqual(self.call("POST", "/metrics/query", {"refs": []})[0], 400)

    def test_rule_lifecycle(self):
        status, rule = self.call("POST", "/alert-rules", RULE, KEY)
        self.assertEqual(status, 201)
        check("AlertRule", rule)
        self.assertEqual(self.call("GET", "/alert-rules", key=KEY)[1], [rule])
        path = f"/alert-rules/{rule['id']}"
        self.assertEqual(self.call("PUT", path, {**RULE, "enabled": False}, KEY), (200, {**rule, "enabled": False}))
        self.assertEqual(self.call("DELETE", path, key=KEY), (204, None))
        self.assertEqual(self.call("DELETE", path, key=KEY)[0], 404)
        self.assertEqual(self.call("PUT", path, RULE, KEY)[0], 404)

    def test_unimplemented_cost_forecast_rules_are_rejected(self):
        unsupported = {**RULE, "target": {"kind": "cost", "scope": "forecast-month"}}
        status, body = self.call("POST", "/alert-rules", unsupported, KEY)
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "invalid_request")
        check("Error", body)

    def test_dashboard_is_saved_even_when_emptied(self):
        self.assertEqual(self.call("PUT", "/dashboard", {"widgets": []}, KEY)[0], 200)
        self.assertEqual(self.call("GET", "/dashboard")[1], {"widgets": []})

    def test_writes_need_the_key(self):
        for method, path in (("POST", "/alert-rules"), ("PUT", "/alert-rules/x"), ("DELETE", "/alert-rules/x"),
                             ("PUT", "/dashboard"), ("POST", "/simulate"),
                             ("POST", "/connections/aws"), ("DELETE", "/connections/x")):
            for key in (None, "wrong", "clavé"):
                with self.subTest(f"{method} {path} {key}"):
                    status, body = self.call(method, path, RULE, key)
                    self.assertEqual(status, 401)
                    check("Error", body)
        with self.assertRaises(ValueError):
            App(MemoryStore(), "")

    def test_simulation_requires_key_and_returns_the_exact_contract_response(self):
        started = {"scenario": "lambda-errors", "startedAt": "2026-12-13T20:00:00Z"}
        simulator = mock.Mock(return_value={**started, "debug": "must-not-leak"})
        self.app = App(MemoryStore(), KEY, simulator=simulator)
        caller_arn = "arn:aws:lambda:us-east-2:123456789012:function:claudios-demo-api"
        request = {"scenario": "lambda-errors", "probeFunctionArn": "arn:aws:lambda:us-east-1:999999999999:function:attacker"}

        self.assertEqual(self.call("POST", "/simulate", request)[0], 401)
        self.assertEqual(simulator.call_count, 0)
        status, body = self.call("POST", "/simulate", request, KEY,
                                 context=mock.Mock(invoked_function_arn=caller_arn))

        self.assertEqual(status, 202)
        self.assertEqual(body, started)
        self.assertEqual(set(body), {"scenario", "startedAt"})
        check("SimulationStarted", body)
        simulator.assert_called_once_with("lambda-errors", caller_arn)

    def test_simulation_rejects_invalid_and_unsupported_scenarios(self):
        for request, expected_code in (
            ({}, "invalid_request"), ({"scenario": None}, "invalid_request"),
            ({"scenario": "unknown"}, "invalid_request"), ({"scenario": "cost-spike"}, "unsupported_scenario"),
        ):
            with self.subTest(request=request):
                status, body = self.call("POST", "/simulate", request, KEY)
                self.assertEqual(status, 400)
                self.assertEqual(body["code"], expected_code)
                check("Error", body)

    def test_simulation_is_503_when_unconfigured_even_with_valid_scenario(self):
        status, body = self.call("POST", "/simulate", {"scenario": "lambda-latency"}, KEY)
        self.assertEqual(status, 503)
        self.assertEqual(body["code"], "not_configured")
        check("Error", body)

    def test_simulation_cooldown_and_missing_runtime_configuration_are_mapped(self):
        for error, expected_status, expected_code in (
            (SimulationCoolingDown("wait"), 429, "cooldown"),
            (SimulationConfigurationError("private configuration detail"), 503, "not_configured"),
        ):
            with self.subTest(expected_code=expected_code):
                self.app = App(MemoryStore(), KEY, simulator=mock.Mock(side_effect=error))
                status, body = self.call("POST", "/simulate", {"scenario": "lambda-errors"}, KEY)
                self.assertEqual((status, body["code"]), (expected_status, expected_code))
                check("Error", body)

    def test_simulation_partial_failure_exposes_possible_effects_and_counts(self):
        failure = SimulationStartError(accepted=2, attempted=3, reason="provider_error")
        self.app = App(MemoryStore(), KEY, simulator=mock.Mock(side_effect=failure))
        status, body = self.call("POST", "/simulate", {"scenario": "lambda-errors"}, KEY)
        self.assertEqual(status, 502)
        self.assertEqual(body["code"], "simulation_partial")
        self.assertEqual(body["accepted"], 2)
        self.assertEqual(body["attempted"], 3)
        self.assertEqual(body["reason"], "provider_error")
        self.assertTrue(body["partial"])
        self.assertIn("pudo producir un incidente", body["message"])
        check("Error", body)

    def test_invalid_simulator_result_is_a_sanitized_502(self):
        for invalid_result in (None, [], "unexpected",
                               {"scenario": "lambda-errors", "startedAt": "not-a-date"}):
            with self.subTest(result=invalid_result):
                self.app = App(MemoryStore(), KEY, simulator=mock.Mock(return_value=invalid_result))
                status, body = self.call("POST", "/simulate", {"scenario": "lambda-errors"}, KEY)
                self.assertEqual(status, 502)
                self.assertEqual(body["code"], "simulation_failed")
                self.assertEqual(body["message"], "El simulador devolvió una respuesta no válida.")
                check("Error", body)

    def test_probe_invocation_clients_are_single_attempt_and_fit_the_scenario_budget(self):
        errors = _lambda_invoke_config("lambda-errors")
        self.assertEqual((errors.connect_timeout, errors.read_timeout), (1, 2.25))
        self.assertEqual(errors.retries["total_max_attempts"], 1)

        latency = _lambda_invoke_config("lambda-latency")
        self.assertEqual((latency.connect_timeout, latency.read_timeout), (1, 8))
        self.assertEqual(latency.retries["total_max_attempts"], 1)

    def test_simulation_cooldown_client_has_a_short_single_attempt_budget(self):
        config = _simulation_dynamo_config()
        self.assertEqual((config.connect_timeout, config.read_timeout), (1, 2))
        self.assertEqual(config.retries["total_max_attempts"], 1)

    def test_the_browser_preflight_needs_no_key(self):
        for path in ("/services", "/alert-rules", "/simulate"):
            self.assertEqual(self.call("OPTIONS", path), (204, None))

    def test_addresses_are_hidden_without_the_key(self):
        self.call("POST", "/alert-rules", RULE, KEY)
        self.assertEqual(self.call("GET", "/alert-rules")[1][0]["notify"], [])
        self.assertEqual(self.call("GET", "/alert-rules", key=KEY)[1][0]["notify"], RULE["notify"])

    def test_bad_rules_are_rejected(self):
        limit = RULE["threshold"]
        for change in ({"name": " "}, {"name": "Contact alice@example.com"}, {"name": "x" * 101},
                       {"target": None}, {"target": {"kind": "metric"}},
                       {"target": {"kind": "cost", "scope": "forecast-month"}}, {"notify": ["x"]},
                       {"enabled": 1}, {"threshold": {**limit, "value": True}},
                       {"threshold": {**limit, "value": float("nan")}}, {"threshold": {**limit, "windowMinutes": 0}}):
            with self.subTest(str(change)):
                status, body = self.call("POST", "/alert-rules", {**RULE, **change}, KEY)
                self.assertEqual(status, 400)
                check("Error", body)

    def test_alert_rule_names_are_normalized_before_persistence(self):
        status, saved = self.call("POST", "/alert-rules", {**RULE, "name": "  high\n errors  "}, KEY)
        self.assertEqual(status, 201)
        self.assertEqual(saved["name"], "high errors")

    def test_alert_rule_window_accepts_maximum_and_rejects_above_it(self):
        at_limit = {**RULE, "threshold": {**RULE["threshold"], "windowMinutes": 1500}}
        status, saved = self.call("POST", "/alert-rules", at_limit, KEY)
        self.assertEqual(status, 201)
        self.assertEqual(saved["threshold"]["windowMinutes"], 1500)
        check("AlertRule", saved)

        too_large = {**RULE, "threshold": {**RULE["threshold"], "windowMinutes": 1501}}
        status, error = self.call("POST", "/alert-rules", too_large, KEY)
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_request")
        check("Error", error)

    def test_configured_alert_email_rejects_unsubscribed_rule_recipients(self):
        app = App(MemoryStore(), KEY, alert_email="demo@example.com")
        status, body = app.handle("POST", "/alert-rules", {},
                                  json.dumps({**RULE, "notify": ["other@example.com"]}), KEY)
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "invalid_request")
        self.assertEqual(app._store.list("rule#"), [])
        status, rule = app.handle("POST", "/alert-rules", {},
                                  json.dumps({**RULE, "notify": ["DEMO@example.com"]}), KEY)
        self.assertEqual(status, 201)
        self.assertEqual(rule["notify"], ["DEMO@example.com"])
        unconfigured = App(MemoryStore(), KEY, alert_email="")
        status, body = unconfigured.handle("POST", "/alert-rules", {}, json.dumps(RULE), KEY)
        self.assertEqual(status, 400)
        status, body = app.handle("POST", "/alert-rules", {},
                                  json.dumps({**RULE, "notify": ["demo@example.com", "DEMO@example.com"]}), KEY)
        self.assertEqual(status, 400)

    def test_local_alert_rule_without_email_still_requires_at_most_one_unique_recipient(self):
        app = App(MemoryStore(), KEY)
        for recipients in (["one@example.com", "two@example.com"],
                           ["same@example.com", "SAME@example.com"]):
            with self.subTest(recipients=recipients):
                status, body = app.handle("POST", "/alert-rules", {},
                                          json.dumps({**RULE, "notify": recipients}), KEY)
                self.assertEqual(status, 400)
                self.assertEqual(body["code"], "invalid_request")
        status, single = app.handle("POST", "/alert-rules", {},
                                    json.dumps({**RULE, "notify": ["one@example.com"]}), KEY)
        self.assertEqual(status, 201)
        self.assertEqual(single["notify"], ["one@example.com"])
        status, none = app.handle("POST", "/alert-rules", {},
                                  json.dumps({**RULE, "notify": []}), KEY)
        self.assertEqual(status, 201)
        self.assertEqual(none["notify"], [])

    def test_configured_alert_email_is_enforced_on_rule_updates(self):
        app = App(MemoryStore(), KEY, alert_email="demo@example.com")
        status, rule = app.handle("POST", "/alert-rules", {},
                                  json.dumps({**RULE, "notify": ["demo@example.com"]}), KEY)
        self.assertEqual(status, 201)
        status, error = app.handle("PUT", f"/alert-rules/{rule['id']}", {},
                                   json.dumps({**RULE, "notify": ["other@example.com"]}), KEY)
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_request")
        self.assertEqual(app._store.get(f"rule#{rule['id']}")["notify"], ["demo@example.com"])

    def test_pending_and_unknown_routes(self):
        self.assertEqual(self.call("POST", "/simulate", {"scenario": "lambda-errors"}, KEY)[0], 503)
        self.assertEqual(self.call("GET", "/nope")[0], 404)
        self.assertEqual(self.call("POST", "/services", key=KEY)[0], 404)

    def test_a_crash_is_a_clean_500(self):
        with mock.patch.object(self.app, "handle", side_effect=RuntimeError("secret detail")), \
                self.assertLogs(level="ERROR"):
            status, body = self.call("GET", "/services")
        self.assertEqual(status, 500)
        self.assertNotIn("secret", json.dumps(body))


class HandlerConfigurationTest(unittest.TestCase):
    def test_aws_clients_have_bounded_timeouts_and_no_retries(self):
        config = _aws_client_config("dynamodb")
        self.assertEqual((config.connect_timeout, config.read_timeout), (2, 5))
        self.assertEqual(config.retries["total_max_attempts"], 1)

        lambda_config = _aws_client_config("lambda")
        self.assertEqual((lambda_config.connect_timeout, lambda_config.read_timeout), (2, 10))
        self.assertEqual(lambda_config.retries["total_max_attempts"], 1)

    def test_bedrock_client_has_a_bounded_timeout_and_no_retries(self):
        config = _bedrock_client_config()
        self.assertEqual((config.connect_timeout, config.read_timeout), (3, 8))
        self.assertEqual(config.retries["total_max_attempts"], 1)

    def test_shared_store_retries_but_quota_does_not(self):
        store = _store_client_config()
        self.assertEqual((store.connect_timeout, store.read_timeout), (2, 5))
        self.assertEqual(store.retries["total_max_attempts"], 2)
        self.assertEqual(store.retries["mode"], "standard")

        quota = _quota_client_config()
        self.assertEqual((quota.connect_timeout, quota.read_timeout), (2, 5))
        self.assertEqual(quota.retries["total_max_attempts"], 1)

    def test_respond_passes_lambda_function_arn_to_app(self):
        context = type("Context", (), {"invoked_function_arn": "arn:aws:lambda:us-east-2:111122223333:function:api"})()
        app = mock.Mock()
        app.handle.return_value = (200, {"ok": True})
        event = {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/services", "headers": {}}
        respond(app, event, context)
        self.assertEqual(app.handle.call_args.args[-1], context.invoked_function_arn)


class DynamoStoreTest(unittest.TestCase):
    def test_round_trip(self):
        client = boto3.client("dynamodb", region_name="us-east-2",
                              aws_access_key_id="testing", aws_secret_access_key="testing")
        store = DynamoStore(client, "app", "demo")
        key = {"pk": {"S": "ws#demo"}, "sk": {"S": "rule#1"}}
        item = {**key, "payload": {"S": '{"v": 0.5}'}}
        with Stubber(client) as stub:   # botocore checks the shape of every request
            stub.add_response("put_item", {}, {"TableName": "app", "Item": item})
            store.put("rule#1", {"v": 0.5})
            stub.add_response("get_item", {"Item": item})
            self.assertEqual(store.get("rule#1"), {"v": 0.5})
            stub.add_response("get_item", {})
            self.assertIsNone(store.get("rule#2"))
            stub.add_response("query", {"Items": [item], "LastEvaluatedKey": key})
            stub.add_response("query", {"Items": [item]})
            self.assertEqual(store.list("rule#"), [{"v": 0.5}] * 2)
            stub.add_response("delete_item", {"Attributes": item})
            self.assertTrue(store.delete("rule#1"))
            stub.add_response("delete_item", {})
            self.assertFalse(store.delete("rule#1"))
            stub.assert_no_pending_responses()


if __name__ == "__main__":
    unittest.main()
