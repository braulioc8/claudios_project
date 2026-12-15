import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import yaml
import boto3
from botocore.stub import Stubber
from jsonschema import Draft202012Validator, FormatChecker

from backend.connectors.aws.logs import logs


NOW = datetime(2026, 12, 13, 0, 0, tzinfo=timezone.utc)
AT = int(NOW.timestamp() * 1000)
CONNECTION = {"id": "conn-test", "provider": "aws", "status": "connected",
              "regions": ["us-east-1", "us-east-2"]}


class FakeLogsClient:
    def __init__(self, *, groups=(), events=None, fail=None):
        self.groups = list(groups)
        self.events = events or {}
        self.fail = fail
        self.requests = []

    def describe_log_groups(self, **kwargs):
        self.requests.append(("describe", kwargs))
        if self.fail == "describe":
            raise RuntimeError("secret provider detail")
        if kwargs.get("nextToken") == "groups-page-2":
            return {"logGroups": [{"logGroupName": name} for name in self.groups[1:]]}
        first = {"logGroups": [{"logGroupName": name} for name in self.groups[:1]]}
        if len(self.groups) > 1:
            first["nextToken"] = "groups-page-2"
        return first

    def filter_log_events(self, **kwargs):
        self.requests.append(("filter", kwargs))
        if self.fail == "filter":
            raise RuntimeError("secret provider detail")
        events = self.events.get(kwargs["logGroupName"], [])
        if kwargs.get("nextToken") == "events-page-2":
            return {"events": events[1:]}
        first = {"events": events[:1]}
        if len(events) > 1:
            first["nextToken"] = "events-page-2"
        return first


class LogReaderTests(unittest.TestCase):
    def test_redacts_and_sorts_across_regions_and_pages(self):
        east = FakeLogsClient(groups=["/aws/lambda/one", "/aws/apigateway/demo"], events={
            "/aws/lambda/one": [
                {"eventId": "1", "timestamp": AT - 60000,
                 "message": "INFO email=person@example.org"},
                {"eventId": "2", "timestamp": AT - 10000,
                 "message": "ERROR password=very-secret"},
            ],
            "/aws/apigateway/demo": [
                {"eventId": "3", "timestamp": AT - 40000, "message": "WARN token=hidden-value"},
            ],
        })
        west = FakeLogsClient(groups=["/aws/lambda/two"], events={
            "/aws/lambda/two": [
                {"eventId": "4", "timestamp": AT - 20000,
                 "message": "ERROR Authorization: Bearer secret-token"},
            ],
        })
        clients = {"us-east-1": east, "us-east-2": west}
        result = logs(CONNECTION, client_factory=lambda _connection, region: clients[region], now=NOW)
        self.assertEqual([entry["level"] for entry in result], ["error", "error", "warn", "info"])
        self.assertEqual([entry["service"] for entry in result],
                         ["AWS/Lambda", "AWS/Lambda", "AWS/ApiGateway", "AWS/Lambda"])
        self.assertTrue(all(entry["provenance"] == {"origin": "real", "fetchedAt": "2026-12-13T00:00:00Z"} for entry in result))
        for entry in result:
            self.assertEqual(set(entry), {"connectionId", "service", "at", "level", "message", "provenance"})
            self.assertIn("[redacted]", entry["message"])
        self.assertNotIn("very-secret", repr(result))
        self.assertNotIn("person@example.org", repr(result))
        self.assertNotIn("secret-token", repr(result))
        self.assertEqual(east.requests[0][1], {"limit": 50})
        self.assertEqual(east.requests[2][1]["logGroupName"], "/aws/lambda/one")
        self.assertIs(east.requests[2][1]["startFromHead"], False)
        contract = yaml.safe_load((Path(__file__).resolve().parents[4] / "contract/openapi.yaml").read_text(encoding="utf-8"))
        schema = {"type": "array", "items": {"$ref": "#/components/schemas/LogEntry"},
                  "components": contract["components"]}
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(result)

    def test_empty_results_and_filters(self):
        client = FakeLogsClient(groups=["/aws/lambda/one"], events={
            "/aws/lambda/one": [{"eventId": "1", "timestamp": AT - 10000,
                                  "message": "WARN no private data"}]
        })
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        factory = lambda _connection, _region: client
        self.assertEqual([], logs(connection, client_factory=factory, level="error", now=NOW))
        self.assertEqual([], logs(connection, client_factory=factory, service="AWS/RDS", now=NOW))
        self.assertEqual([], logs(connection, client_factory=lambda *_: FakeLogsClient(), now=NOW))

    def test_orders_events_within_the_same_second(self):
        group = "/aws/lambda/one"
        client = FakeLogsClient(groups=[group], events={group: [
            {"eventId": "old", "timestamp": AT - 1000, "message": "older"},
            {"eventId": "new", "timestamp": AT - 999, "message": "newer"},
        ]})
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        result = logs(connection, client_factory=lambda *_: client, now=NOW, limit=1)
        self.assertEqual([item["message"] for item in result], ["newer"])

    def test_provider_error_is_sanitized_and_not_partial(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        for failure in ("describe", "filter"):
            with self.subTest(failure=failure):
                client = FakeLogsClient(groups=["/aws/lambda/one"], fail=failure)
                with self.assertRaisesRegex(RuntimeError, "CloudWatch Logs") as caught:
                    logs(connection, client_factory=lambda *_: client, now=NOW)
                self.assertNotIn("secret provider detail", str(caught.exception))
        with self.assertRaisesRegex(RuntimeError, "client unavailable") as caught:
            logs(connection, client_factory=lambda *_: (_ for _ in ()).throw(
                RuntimeError("secret provider detail")), now=NOW)
        self.assertNotIn("secret provider detail", str(caught.exception))

    def test_invalid_scope_and_limit_rejected_before_client_call(self):
        def factory(*_):
            self.fail("client must not be requested")
        with self.assertRaises(ValueError):
            logs({**CONNECTION, "status": "pending"}, client_factory=factory, now=NOW)
        with self.assertRaises(ValueError):
            logs(CONNECTION, client_factory=factory, limit=501, now=NOW)
        with self.assertRaises(ValueError):
            logs(CONNECTION, client_factory=factory, now=NOW.replace(tzinfo=None))

    def test_repeated_pagination_token_is_an_error(self):
        class StuckClient(FakeLogsClient):
            def describe_log_groups(self, **_kwargs):
                return {"logGroups": [], "nextToken": "stuck"}
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        with self.assertRaisesRegex(RuntimeError, "pagination token"):
            logs(connection, client_factory=lambda *_: StuckClient(), now=NOW)

    def test_group_limit_fails_instead_of_returning_partial_data(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        client = FakeLogsClient(groups=[f"/aws/lambda/function-{i}" for i in range(101)])
        with patch("backend.connectors.aws.logs._MAX_TOTAL_PAGES", 1000):
            with self.assertRaisesRegex(RuntimeError, "group limit exceeded"):
                logs(connection, client_factory=lambda *_: client, now=NOW)

    def test_event_scan_limits_fail_instead_of_returning_partial_data(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        group = "/aws/lambda/one"
        events = [
            {"eventId": "one", "timestamp": AT - 1000, "message": "first"},
            {"eventId": "two", "timestamp": AT - 500, "message": "second"},
        ]
        client = FakeLogsClient(groups=[group], events={group: events})
        with patch("backend.connectors.aws.logs._MAX_EVENTS_SCANNED", 1):
            with self.assertRaisesRegex(RuntimeError, "event scan limit exceeded"):
                logs(connection, client_factory=lambda *_: client, now=NOW)
        self.assertEqual(client.requests[1][1]["limit"], 50)

    def test_event_size_limit_fails_instead_of_returning_partial_data(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        group = "/aws/lambda/one"
        client = FakeLogsClient(groups=[group], events={group: [
            {"eventId": "one", "timestamp": AT - 1000, "message": "message too large"},
        ]})
        with patch("backend.connectors.aws.logs._MAX_EVENT_BYTES", 5):
            with self.assertRaisesRegex(RuntimeError, "event size limit exceeded"):
                logs(connection, client_factory=lambda *_: client, now=NOW)

    def test_duplicate_events_still_count_toward_scanned_bytes(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        group = "/aws/lambda/one"
        duplicate = {"eventId": "same", "timestamp": AT - 1000, "message": "12345"}
        client = FakeLogsClient(groups=[group], events={group: [duplicate, duplicate]})
        with patch("backend.connectors.aws.logs._MAX_EVENT_BYTES", 8):
            with self.assertRaisesRegex(RuntimeError, "event size limit exceeded"):
                logs(connection, client_factory=lambda *_: client, now=NOW)

    def test_page_limits_fail_instead_of_returning_partial_data(self):
        connection = {**CONNECTION, "regions": ["us-east-1"]}

        class EndlessPages(FakeLogsClient):
            def __init__(self):
                super().__init__()
                self.page = 0

            def describe_log_groups(self, **_kwargs):
                self.page += 1
                return {"logGroups": [], "nextToken": f"page-{self.page}"}

        with self.assertRaisesRegex(RuntimeError, "exceeded the page limit"):
            logs(connection, client_factory=lambda *_: EndlessPages(), now=NOW)

        connection = {**CONNECTION, "regions": ["us-east-1", "us-east-2"]}
        clients = {region: FakeLogsClient() for region in connection["regions"]}
        with patch("backend.connectors.aws.logs._MAX_TOTAL_PAGES", 1):
            with self.assertRaisesRegex(RuntimeError, "total page limit exceeded"):
                logs(connection, client_factory=lambda _connection, region: clients[region], now=NOW)

    def test_botocore_accepts_the_read_only_requests(self):
        client = boto3.client("logs", region_name="us-east-1",
                              aws_access_key_id="test", aws_secret_access_key="test")
        connection = {**CONNECTION, "regions": ["us-east-1"]}
        with Stubber(client) as stub:
            stub.add_response("describe_log_groups",
                              {"logGroups": [{"logGroupName": "/aws/lambda/demo"}]},
                              {"limit": 50})
            stub.add_response("filter_log_events",
                              {"events": [{"eventId": "event-1", "timestamp": AT - 1000,
                                           "message": "ERROR password=secret"}]},
                              {"logGroupName": "/aws/lambda/demo", "startTime": AT - 3600000,
                               "endTime": AT + 1, "limit": 50, "startFromHead": False})
            result = logs(connection, client_factory=lambda *_: client, now=NOW)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["message"], "ERROR password=[redacted]")


if __name__ == "__main__":
    unittest.main()
