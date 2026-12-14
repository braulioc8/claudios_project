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
SCHEMAS = yaml.safe_load((ROOT / "contract" / "openapi.yaml").read_text(encoding="utf-8"))["components"]["schemas"]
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
