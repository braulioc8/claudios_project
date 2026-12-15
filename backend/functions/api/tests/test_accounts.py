"""The API with a connected AWS account: real connectors and DynamoDB conditions, simulated AWS answers."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from urllib.parse import parse_qs, urlsplit

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws

from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import InMemoryCostCache
from backend.functions.api.accounts import Accounts
from backend.functions.api.app import App
from backend.functions.api.aws import AwsAccounts
from backend.functions.api.connections import PENDING_SECONDS, DynamoConnectionStore
from backend.functions.api.store import MemoryStore
from backend.functions.api.tests.test_api import KEY, check

ROLE = "arn:aws:iam::123456789012:role/claudios-readonly-test"
OTHER_ROLE = "arn:aws:iam::123456789012:role/claudios-readonly-other"
CONFIG = AwsConnectConfig("us-east-2", "https://bucket.s3.us-east-2.amazonaws.com/connect-role.yaml",
                          "arn:aws:iam::123456789012:role/claudios-api")


class FakeAws:
    """Answers as the AWS clients do, and counts the calls that matter."""

    def __init__(self):
        self.external_id, self.now = None, datetime.now(timezone.utc)
        self.assumed, self.cost_calls, self.cost_fails, self.namespaces = 0, [], False, ["AWS/Lambda"]
        self.exact, self.alarms, self.metric_calls, self.metrics_fail = True, True, 0, False
        self.amount = "1.5"

    def __call__(self, service, region=None, credentials=None):
        if service != "sts" and (credentials or {}).get("SessionToken") != "t":
            raise AssertionError(f"{service} was used without the connection's credentials")
        self.region = region
        return self

    def assume_role(self, **request):
        if self.exact and request.get("ExternalId") != self.external_id:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "AssumeRole")
        self.assumed += 1
        return {"Credentials": {"AccessKeyId": "a", "SecretAccessKey": "s", "SessionToken": "t",
                                "Expiration": self.now + timedelta(hours=1)}}

    def list_metrics(self, **_):
        return {"Metrics": [{"Namespace": n, "MetricName": "Errors", "Dimensions": []} for n in self.namespaces]}

    def describe_alarms(self, **_):
        return {"MetricAlarms": [{"Namespace": "AWS/Lambda", "StateValue": "OK"}] if self.alarms else []}

    def get_metric_data(self, **request):
        self.metric_calls += 1
        if self.metrics_fail:
            raise RuntimeError("denied")
        return {"MetricDataResults": [{"Id": q["Id"], "StatusCode": "Complete", "Timestamps": [self.now], "Values": [2.0]}
                                      for q in request["MetricDataQueries"]]}

    def get_cost_and_usage(self, **request):
        self.cost_calls.append((self.region, request["TimePeriod"]))
        if self.cost_fails:
            raise RuntimeError("not enabled")
        return {"ResultsByTime": [{"Groups": [{"Keys": ["AWS Lambda"],
                                               "Metrics": {"UnblendedCost": {"Amount": self.amount, "Unit": "USD"}}}]}]}

    def describe_log_groups(self, **_):
        return {"logGroups": [{"logGroupName": "/aws/lambda/x"}]}

    def filter_log_events(self, **_):
        return {"events": [{"timestamp": int(self.now.timestamp() * 1000) - 1000, "message": "ERROR password=hunter2"}]}


@mock_aws
class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.dynamo = boto3.client("dynamodb", region_name="us-east-2", aws_access_key_id="testing",
                                   aws_secret_access_key="testing")
        self.dynamo.create_table(
            TableName="app", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "sk")],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}])
        self.aws, self.late = FakeAws(), 0
        self.connections = DynamoConnectionStore(self.dynamo, "app", clock=lambda: self.aws.now.timestamp() + self.late)
        self.app = self.make_app(CONFIG)

    def make_app(self, config):
        return App(MemoryStore(), KEY, Accounts("demo", self.connections, {"aws": AwsAccounts(
            workspace="demo", store=self.connections, client=self.aws, cost_cache=InMemoryCostCache(), connect=config,
            clock=lambda: self.aws.now)}))

    def call(self, method, path, body=None, key=KEY, query=None):
        return self.app.handle(method, path, query or {}, json.dumps(body) if body is not None else None, key)

    def start(self):
        status, link = self.call("POST", "/connections/aws/start")
        self.assertEqual(status, 200)
        check("ConnectStart", link)
        self.aws.external_id = link["externalId"]
        return link

    def connect(self, regions=("us-east-2",)):
        request = {"roleArn": ROLE, "externalId": self.start()["externalId"], "name": "Mi cuenta",
                   "regions": list(regions)}
        status, connection = self.call("POST", "/connections/aws", request)
        self.assertEqual(status, 201, connection)
        check("Connection", connection)
        return connection, request

    def this_month(self):
        today = self.aws.now.date()
        return {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}

    def test_the_link_carries_our_role_and_template(self):
        link = self.start()
        sent = parse_qs(urlsplit(link["url"]).fragment.partition("?")[2])
        self.assertEqual(sent["param_ClaudiosPrincipalArn"], [CONFIG.principal_arn])
        self.assertEqual(sent["param_ExternalId"], [link["externalId"]])
        self.assertEqual(self.call("GET", "/connections")[1][0]["id"], "conn-aws-1")   # pending: still the examples

    def test_connect_retry_and_disconnect(self):
        connection, request = self.connect()
        self.assertEqual(self.call("POST", "/connections/aws", request), (201, connection))
        self.assertEqual(self.call("POST", "/connections/aws", {**request, "roleArn": OTHER_ROLE})[0], 400)
        public = self.call("GET", "/connections", key=None)[1]
        self.assertEqual(public, [])   # no AWS account is public without an explicit allowlist
        self.app._public_aws_connection_id = connection["id"]
        public = self.call("GET", "/connections", key=None)[1]
        self.assertEqual(public, [connection])
        self.assertNotIn(ROLE, json.dumps(public))
        self.assertNotIn(request["externalId"], json.dumps(public))
        path = f"/connections/{connection['id']}"
        self.assertEqual(self.call("DELETE", path), (204, None))
        self.assertEqual(self.call("DELETE", path)[0], 404)
        self.assertEqual(self.call("GET", "/services")[1][0]["provenance"]["origin"], "demo")

    def test_bad_connections_are_rejected(self):
        good = {"roleArn": ROLE, "externalId": self.start()["externalId"]}
        for bad in ([], {}, {**good, "roleArn": "x"}, {**good, "externalId": "z" * 40}, {**good, "regions": []}):
            with self.subTest(str(bad)):
                status, error = self.call("POST", "/connections/aws", bad)
                self.assertEqual(status, 400)
                check("Error", error)
        self.aws.external_id = "another"   # what AWS answers when the role trusts someone else
        self.assertEqual(self.call("POST", "/connections/aws", good)[1]["code"], "access_denied")
        self.aws.exact = False
        self.assertEqual(self.call("POST", "/connections/aws", good)[1]["code"], "external_id_not_enforced")
        self.aws.exact, self.aws.external_id, self.late = True, good["externalId"], PENDING_SECONDS + 1
        self.assertEqual(self.call("POST", "/connections/aws", good)[0], 400)

    def test_concurrent_registrations_keep_the_first(self):
        external_id = self.start()["externalId"]
        id_ = next(iter(self.dynamo.scan(TableName="app")["Items"]))["sk"]["S"].partition("#")[2]
        first = {"id": id_, "name": "a"}
        self.assertEqual(self.connections.complete("demo", external_id, ROLE, first), first)
        self.assertEqual(self.connections.complete("demo", external_id, ROLE, {"id": id_, "name": "b"}), first)
        with self.assertRaises(ValueError):
            self.connections.complete("demo", external_id, OTHER_ROLE, first)
        self.assertNotIn("ttl", self.dynamo.scan(TableName="app")["Items"][0])   # a connection never expires

    def test_every_read_is_real_and_follows_the_contract(self):
        connection, _ = self.connect()
        self.app._public_aws_connection_id = connection["id"]
        services = self.call("GET", "/services", key=None)[1]
        check("Service", services, many=True)
        self.assertEqual([(s["key"], s["health"], s["monthToDateCostUsd"]) for s in services], [("AWS/Lambda", "ok", 1.5)])
        metrics = self.call("GET", f"/services/{services[0]['id']}/metrics", key=None)[1]
        check("MetricDescriptor", metrics, many=True)
        query = {"refs": [metrics[0]["ref"]], "from": "2026-12-13T00:00:00Z", "to": "2026-12-13T03:00:00Z"}
        series = self.call("POST", "/metrics/query", query, key=None)[1]
        check("Series", series, many=True)
        costs = self.call("GET", "/costs", key=None, query=self.this_month())[1]
        check("CostItem", costs, many=True)
        logs = self.call("GET", "/logs", key=None, query={"limit": "5"})[1]
        check("LogEntry", logs, many=True)
        self.assertNotIn("hunter2", json.dumps(logs))
        for item in services + series + costs + logs:
            self.assertEqual(item["provenance"]["origin"], "real")
            self.assertEqual(item.get("connectionId", connection["id"]), connection["id"])
        self.assertEqual(len(self.aws.cost_calls), 1)   # /services and /costs share the cached answer
        self.assertEqual(self.aws.cost_calls[0][0], "us-east-1")

    def test_examples_disappear_once_connected(self):
        self.connect()
        for path, empty in (("/alerts", []), ("/alert-rules", []), ("/dashboard", {"widgets": []})):
            self.assertEqual(self.call("GET", path), (200, empty))
        ref = {"connectionId": "conn-aws-1", "service": "AWS/Lambda", "metric": "Errors", "stat": "Sum"}
        body = {"refs": [ref], "from": "2026-12-13T00:00:00Z", "to": "2026-12-13T03:00:00Z"}
        self.assertEqual(self.call("POST", "/metrics/query", body)[0], 400)
        self.assertEqual(self.call("GET", "/services/conn-aws-1:AWS/Lambda:us-east-2/metrics")[0], 404)
        self.assertEqual(self.call("GET", "/services", query={"connectionId": "conn-aws-1"}), (200, []))

    def test_cost_is_not_repeated_across_regions(self):
        self.connect(("us-east-1", "us-east-2"))
        services = self.call("GET", "/services")[1]
        self.assertEqual(len(services), 2)
        self.assertFalse(any("monthToDateCostUsd" in s for s in services))

    def test_services_survive_without_costs(self):
        self.connect()
        self.aws.cost_fails = True
        with self.assertLogs(level="ERROR"):
            status, services = self.call("GET", "/services")
        self.assertEqual((status, "monthToDateCostUsd" in services[0]), (200, False))
        with self.assertLogs(level="ERROR"):
            status, error = self.call("GET", "/costs", query=self.this_month())
        self.assertEqual((status, error["code"]), (502, "provider_failed"))

    def test_health_without_alarms_is_checked_once_every_few_minutes(self):
        self.connect()
        self.aws.alarms = False
        for _ in range(2):
            self.assertEqual(self.call("GET", "/services")[1][0]["health"], "ok")   # 2 errors, the threshold is 5
        self.assertEqual(self.aws.metric_calls, 1)

    def test_services_survive_without_health(self):
        self.connect()
        self.aws.alarms, self.aws.metrics_fail = False, True
        with self.assertLogs("backend.functions.api.aws", "ERROR"):
            status, services = self.call("GET", "/services")
        self.assertEqual((status, services[0]["health"]), (200, "unknown"))

    def test_a_cost_of_zero_is_an_answer(self):
        self.connect()
        self.aws.amount = "0"
        self.assertEqual(self.call("GET", "/services")[1][0]["monthToDateCostUsd"], 0)
        costs = self.call("GET", "/costs", query=self.this_month())[1]
        check("CostItem", costs, many=True)
        self.assertEqual([c["amountUsd"] for c in costs], [0])

    def test_only_the_team_can_ask_for_other_months(self):
        self.connect()
        old = {"from": "2026-01-01", "to": "2026-01-31"}
        self.assertEqual(self.call("GET", "/costs", key=None, query=old)[0], 401)
        self.assertEqual(self.aws.cost_calls, [])
        self.assertEqual(self.call("GET", "/costs", query=old)[0], 200)
        for bad in ({}, {"from": "x", "to": "y"}, {"from": "2026-02-01", "to": "2026-01-01"}):
            self.assertEqual(self.call("GET", "/costs", query=bad)[0], 400)

    def test_metric_ranges_are_bounded(self):
        self.connect()
        ref = self.call("GET", f"/services/{self.call('GET', '/services')[1][0]['id']}/metrics")[1][0]["ref"]
        for change in ({"to": "2027-12-13T00:00:00Z"}, {"from": "2026-12-13T00:00:00"}, {"periodSeconds": 90},
                       {"periodSeconds": True}, {"to": "2026-12-12T00:00:00Z"}):
            with self.subTest(str(change)):
                body = {"refs": [ref], "from": "2026-12-13T00:00:00Z", "to": "2026-12-13T03:00:00Z", **change}
                self.assertEqual(self.call("POST", "/metrics/query", body)[0], 400)

    def test_credentials_are_reused_until_they_are_about_to_expire(self):
        self.connect()
        self.aws.assumed = 0
        self.call("GET", "/services")
        self.call("GET", "/logs")
        self.assertEqual(self.aws.assumed, 1)
        self.aws.now += timedelta(minutes=56)
        self.call("GET", "/logs")
        self.assertEqual(self.aws.assumed, 2)

    def test_connecting_needs_the_key_and_the_template(self):
        self.assertEqual(self.call("POST", "/connections/aws/start", key=None)[0], 401)
        self.assertEqual(self.call("POST", "/connections/supabase/start")[0], 503)
        self.app = self.make_app(None)
        self.assertEqual(self.call("POST", "/connections/aws/start")[0], 503)


if __name__ == "__main__":
    unittest.main()
