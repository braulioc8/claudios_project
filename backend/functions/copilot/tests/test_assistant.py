"""The assistant behind POST /copilot. Bedrock is simulated, but its requests are checked against the real API shape."""
from datetime import datetime, timedelta, timezone
import json
import pathlib
import unittest
from unittest import mock

import boto3
from botocore.stub import ANY, Stubber
from moto import mock_aws
import yaml

from backend.connectors.aws.costs import InMemoryCostCache
from backend.functions.api.accounts import Accounts
from backend.functions.api.app import App
from backend.functions.api.aws import AwsAccounts
from backend.functions.api.store import MemoryStore
from backend.functions.api.tests.test_accounts import FakeAws
from backend.functions.api.tests.test_api import RULE, check
from backend.functions.copilot.assistant import MAX_ROUNDS, Assistant, DailyQuota, _plain
from backend.functions.copilot.tools import BadCall, Tools

ROOT = pathlib.Path(__file__).resolve().parents[4]

KEYS = {"region_name": "us-east-2", "aws_access_key_id": "testing", "aws_secret_access_key": "testing"}
LAMBDA = "conn-aws-1:AWS/Lambda:us-east-2"


def says(text, reason="end_turn"):
    return reason, [{"text": text}]


def looks_up(name, **request):
    return "tool_use", [{"text": "<thinking>hm</thinking>"},
                        {"toolUse": {"toolUseId": f"id-{name}", "name": name, "input": request}}]


class Quota:
    def __init__(self, left=100):
        self.left = left

    def take(self):
        self.left -= 1
        return self.left >= 0


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.bedrock, self.sent = boto3.client("bedrock-runtime", **KEYS), []
        self.bedrock.meta.events.register("before-parameter-build.bedrock-runtime.Converse",
                                          lambda params, **_: self.sent.append(json.loads(json.dumps(params))))
        self.stub = Stubber(self.bedrock)
        self.stub.activate()
        self.quota, self.seconds, self.store = Quota(), iter(range(0, 1000)), MemoryStore()

    def script(self, *turns):
        for reason, content in turns:
            self.stub.add_response("converse", {
                "output": {"message": {"role": "assistant", "content": content}}, "stopReason": reason,
                "usage": {"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100}, "metrics": {"latencyMs": 1}},
                {"modelId": "us.amazon.nova-lite-v1:0", "messages": ANY, "system": ANY, "inferenceConfig": ANY,
                 "toolConfig": ANY})

    def ask(self, question="¿Hubo errores hoy?", accounts=None, key=None):
        assistant = Assistant(self.bedrock, "us.amazon.nova-lite-v1:0", self.quota, elapsed=lambda: next(self.seconds))
        return App(self.store, "key", accounts, copilot=assistant,
                   public_aws_connection_id="aws-1" if accounts is not None else "").handle(
            "POST", "/copilot", {}, json.dumps({"question": question}), key)

    def found(self, turn=1):
        """What the lookup gave to the model."""
        text = self.sent[turn]["messages"][-1]["content"][0]["toolResult"]["content"][0]["text"]
        return ("error" if text.startswith("Error: ") else "success"), text

    def test_answers_from_our_api_and_says_it_is_an_example(self):
        self.script(looks_up("read_metrics", serviceId=LAMBDA, hours=24), says("<thinking>x</thinking>Lambda dio **7** errores."))
        with self.assertLogs("backend.functions.copilot.assistant", "INFO") as logs:
            status, body = self.ask()
        self.assertEqual((status, body["answer"]), (200, "Con datos de ejemplo: Lambda dio 7 errores."))
        check("CopilotAnswer", body)
        self.assertEqual(body["references"][0]["metric"], "Errors")
        status, text = self.found()
        errors = json.loads(text)[0]
        self.assertEqual((status, errors["total"]), ("success", sum(errors["values"].values())))
        self.assertIn(errors["maxAt"], errors["values"])
        self.assertIn("input=2000 output=200 usd=0.000168 lookups=read_metrics", logs.output[0])
        self.assertNotIn("errores", logs.output[0])

    def test_every_lookup_works_with_the_examples(self):
        self.store.put("rule#1", {"id": "1", **RULE})
        calls = [looks_up("list_services"), looks_up("compare_costs", period="month"), looks_up("read_logs", level="error"),
                 looks_up("list_alerts")]
        self.script(*calls, says("Listo."))
        self.assertEqual(self.ask()[0], 200)
        for turn in range(1, len(calls) + 1):
            status, text = self.found(turn)
            self.assertEqual(status, "success", text)
            self.assertNotIn("recortado", text)
            for address in RULE["notify"]:
                self.assertNotIn(address, text)

    def test_a_wrong_lookup_goes_back_to_the_model(self):
        self.script(looks_up("read_metrics", serviceId="nope", hours=3), looks_up("read_metrics", serviceId=LAMBDA, hours=900),
                    looks_up("run"), looks_up("compare_costs", period="2020"), says("No encontré ese servicio."))
        self.assertEqual(self.ask()[0], 200)
        self.assertEqual([self.found(turn)[0] for turn in range(1, 5)], ["error"] * 4)
        self.assertIn("No existe un servicio", self.found(1)[1])

    def test_it_stops(self):
        self.script(*[looks_up("list_services")] * MAX_ROUNDS)
        self.assertEqual(self.ask()[0], 504)
        self.seconds = iter((0, 1, 2, 60))
        self.script(looks_up("list_services"))
        status, body = self.ask()
        self.assertEqual((status, body["code"]), (504, "too_long"))
        check("Error", body)
        self.stub.assert_no_pending_responses()

    def test_too_many_lookups_at_once(self):
        call = looks_up("list_alerts")[1][1]["toolUse"]
        self.script(("tool_use", [{"toolUse": {**call, "toolUseId": f"id-{i}"}} for i in range(6)]), says("Listo."))
        self.assertEqual(self.ask()[0], 200)
        results = [block["toolResult"] for block in self.sent[1]["messages"][-1]["content"]]
        self.assertEqual([r["toolUseId"] for r in results], [f"id-{i}" for i in range(6)])
        self.assertEqual(["demasiadas" in r["content"][0]["text"] for r in results], [False] * 4 + [True] * 2)

    def test_lookup_limit_applies_across_all_rounds(self):
        call = looks_up("list_alerts")[1][1]["toolUse"]
        turn = lambda *ids: ("tool_use", [{"toolUse": {**call, "toolUseId": item}} for item in ids])
        self.script(turn("id-1", "id-2"), turn("id-3", "id-4"), turn("id-5"), says("Listo."))
        self.assertEqual(self.ask()[0], 200)
        results = [block["toolResult"] for request in self.sent[1:4]
                   for block in request["messages"][-1]["content"]]
        self.assertEqual([result["toolUseId"] for result in results], [f"id-{i}" for i in range(1, 6)])
        self.assertEqual(["demasiadas" in result["content"][0]["text"] for result in results],
                         [False, False, False, False, True])

    def test_tool_call_is_skipped_after_time_budget(self):
        self.script(looks_up("list_services"), says("No hubo tiempo."))
        self.seconds = iter((0, 0, 17, 17))
        status, body = self.ask()
        self.assertEqual((status, body["code"]), (504, "too_long"))
        self.assertEqual(len(self.sent), 1)

    def test_slow_tool_uses_time_budget_and_stops_following_model_calls(self):
        self.script(looks_up("list_services"), says("No hubo tiempo."))
        self.seconds = iter((0, 0, 1, 17, 17))

        def slow_lookup(*_args):
            next(self.seconds)  # the tool finishes after the request budget is gone
            return {"content": [{"text": "datos"}]}

        with mock.patch.object(Assistant, "_look_up", side_effect=slow_lookup):
            status, body = self.ask()
        self.assertEqual((status, body["code"]), (504, "too_long"))
        self.assertEqual(len(self.sent), 1)

    def test_quota_storage_errors_are_retryable_responses(self):
        class BrokenQuota:
            def take(self):
                raise RuntimeError("private storage detail")

        assistant = Assistant(self.bedrock, "us.amazon.nova-lite-v1:0", BrokenQuota())
        status, body = App(self.store, "key", copilot=assistant).handle(
            "POST", "/copilot", {}, '{"question":"¿Qué pasó?"}', None)
        self.assertEqual((status, body["code"]), (503, "temporarily_unavailable"))
        self.assertNotIn("private", json.dumps(body))

    def test_what_cannot_be_answered(self):
        for question in ("", " ", None, "x" * 1001):
            self.assertEqual(self.ask(question)[0], 400)
        self.assertEqual(self.quota.left, 100)   # a bad question is not counted
        self.script(says("<thinking>solo pienso"))
        self.assertEqual(self.ask()[0], 502)
        for code, expected in (("ThrottlingException", 503), ("AccessDeniedException", 502)):
            self.stub.add_client_error("converse", code, "secret detail")
            status, body = self.ask()
            self.assertEqual(status, expected)
            self.assertNotIn("secret", body["message"])
        self.quota.left = 0
        self.assertEqual(self.ask()[0], 429)
        self.assertEqual(App(MemoryStore(), "key").handle("POST", "/copilot", {}, '{"question": "?"}', None)[0], 503)

    def connected(self):
        """A connected AWS account with simulated answers."""
        aws = FakeAws()
        saved = {"id": "aws-1", "provider": "aws", "name": "demo", "status": "connected", "regions": ["us-east-2"]}

        class Connections:
            def list(self, _): return [dict(saved)]
            def update(self, *_): pass

        accounts = AwsAccounts(workspace="demo", store=None, client=aws, cost_cache=InMemoryCostCache(), connect=None)
        accounts._credentials["aws-1"] = {"AccessKeyId": "a", "SecretAccessKey": "s", "SessionToken": "t",
                                          "Expiration": aws.now + timedelta(hours=1)}
        return aws, Accounts("demo", Connections(), {"aws": accounts})

    def test_real_accounts_are_not_called_examples(self):
        aws, accounts = self.connected()
        self.script(looks_up("list_services"), looks_up("read_metrics", serviceId="aws-1:AWS/Lambda:us-east-2", hours=3),
                    looks_up("compare_costs", period="month"), says("Gastaste 1.5 USD."))
        status, body = self.ask("¿Por qué subió mi factura?", accounts, key="key")
        self.assertEqual((status, body["answer"]), (200, "Gastaste 1.5 USD."))
        check("CopilotAnswer", body)
        self.assertEqual(json.loads(self.found(2)[1])[0]["total"], 2.0)
        costs = json.loads(self.found(3)[1])
        self.assertEqual((costs["totalUsd"], costs["previousTotalUsd"], costs["changeUsd"]), (1.5, 1.5, 0))
        self.assertEqual(len(aws.cost_calls), 2)   # this month was already paid for by list_services

    def test_public_copilot_cannot_read_historical_costs(self):
        aws, accounts = self.connected()
        self.script(looks_up("compare_costs", period="month"), says("No pude leer el periodo anterior."))
        status, body = self.ask("¿Por qué subió mi factura?", accounts)
        self.assertEqual(status, 200)
        self.assertEqual(self.found()[0], "error")
        self.assertIn("clave del equipo", self.found()[1])
        self.assertEqual(len(aws.cost_calls), 1)
        self.assertEqual(aws.cost_calls[0][1]["Start"], datetime.now(timezone.utc).date().replace(day=1).isoformat())

    def test_wrong_team_key_cannot_read_historical_costs(self):
        aws, accounts = self.connected()
        self.script(looks_up("compare_costs", period="month"), says("No pude leer el periodo anterior."))
        self.assertEqual(self.ask("¿Por qué subió mi factura?", accounts, key="wrong")[0], 200)
        self.assertEqual(self.found()[0], "error")
        self.assertEqual(len(aws.cost_calls), 1)

    def test_a_failing_provider_is_told_to_the_model(self):
        aws, accounts = self.connected()
        aws.cost_fails = True
        self.script(looks_up("compare_costs", period="week"), says("No pude leer tus costos."))
        self.assertEqual(self.ask(accounts=accounts, key="key")[0], 200)
        self.assertEqual(self.found()[0], "error")


class ToolsTest(unittest.TestCase):
    def ranges(self, day, period):
        asked = []
        Tools(lambda path, query: asked.append((query["from"], query["to"])) or [], None,
              datetime.fromisoformat(day).replace(tzinfo=timezone.utc), False).compare_costs({"period": period})
        return asked

    def test_compares_equivalent_periods(self):
        for day, period, expected in (
            ("2026-12-13", "month", [("2026-12-01", "2026-12-13"), ("2026-11-01", "2026-11-13")]),
            ("2026-03-31", "month", [("2026-03-01", "2026-03-31"), ("2026-02-01", "2026-02-28")]),
            ("2026-01-05", "month", [("2026-01-01", "2026-01-05"), ("2025-12-01", "2025-12-05")]),
            ("2026-12-13", "week", [("2026-12-06", "2026-12-12"), ("2026-11-29", "2026-12-05")]),
        ):
            with self.subTest(f"{day} {period}"):
                self.assertEqual(self.ranges(day, period), expected)

    def test_cost_comparison_is_limited_to_once_per_question(self):
        tools = Tools(lambda _path, _query: [], None, datetime(2026, 12, 13, tzinfo=timezone.utc), False)
        with self.assertRaises(BadCall):
            tools.compare_costs({"period": "invalid"})
        tools.compare_costs({"period": "month"})
        with self.assertRaisesRegex(BadCall, "una comparación"):
            tools.compare_costs({"period": "week"})

    def test_hours_are_shown_in_the_team_time(self):
        series = {"label": "Errores", "unit": "Count", "ref": {"stat": "p95"}, "points": [
            {"t": "2026-12-12T21:00:00Z", "v": 4}, {"t": "2026-12-12T20:00:00Z", "v": 1}]}
        summary = Tools._summary(series)
        self.assertEqual((summary["maxAt"], "total" in summary), ("2026-12-12 15:00", False))

    def test_plain_text(self):
        self.assertEqual(_plain("<thinking>a</thinking>\n## Hola **tú**"), "Hola tú")


class CloudFormationLoader(yaml.SafeLoader):
    pass


def _construct_cloudformation_tag(loader, _suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


CloudFormationLoader.add_multi_constructor("!", _construct_cloudformation_tag)


class CopilotInfrastructureTest(unittest.TestCase):
    def test_copilot_is_off_by_default_and_requests_are_bounded(self):
        template = yaml.load((ROOT / "infra" / "template.yaml").read_text(encoding="utf-8"),
                             Loader=CloudFormationLoader)
        self.assertEqual(template["Parameters"]["CopilotDailyQuestions"]["Default"], 0)
        resources = template["Resources"]
        cache = resources["CacheTable"]["Properties"]
        self.assertEqual(cache["BillingMode"], "PROVISIONED")
        self.assertEqual(cache["ProvisionedThroughput"], {"ReadCapacityUnits": 5, "WriteCapacityUnits": 5})
        route_limits = resources["HttpApi"]["Properties"]["DefaultRouteSettings"]
        self.assertLessEqual(route_limits["ThrottlingBurstLimit"], 5)
        self.assertLessEqual(route_limits["ThrottlingRateLimit"], 3)
        role_policies = resources["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
        assume_role = next(item for item in role_policies if item.get("Action") == "sts:AssumeRole")
        assumed_by = assume_role["Condition"]["ArnEquals"]["lambda:SourceFunctionArn"]
        self.assertTrue(any("${AWS::StackName}-api" in arn for arn in assumed_by))
        bedrock = next(item for item in role_policies if item.get("Action") == "bedrock:InvokeModel")
        self.assertEqual(
            bedrock["Condition"]["ArnEquals"]["lambda:SourceFunctionArn"],
            "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-api",
        )


@mock_aws
class QuotaTest(unittest.TestCase):
    def test_counts_per_day(self):
        dynamo, now = boto3.client("dynamodb", **KEYS), [1765584000.0]
        dynamo.create_table(TableName="cache", BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}])
        quota = DailyQuota(dynamo, "cache", 2, clock=lambda: now[0])
        self.assertEqual([quota.take() for _ in range(3)], [True, True, False])
        now[0] += 86400
        self.assertTrue(quota.take())
