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
        for change in ({"name": " "}, {"target": None}, {"target": {"kind": "metric"}}, {"notify": ["x"]},
                       {"enabled": 1}, {"threshold": {**limit, "value": True}},
                       {"threshold": {**limit, "value": float("nan")}}, {"threshold": {**limit, "windowMinutes": 0}}):
            with self.subTest(str(change)):
                status, body = self.call("POST", "/alert-rules", {**RULE, **change}, KEY)
                self.assertEqual(status, 400)
                check("Error", body)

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
