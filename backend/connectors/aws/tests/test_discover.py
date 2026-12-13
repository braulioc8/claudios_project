"""Contract and failure tests for AWS service discovery without an AWS account."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

from backend.connectors.aws.discover import discover


CONNECTED = {
    "id": "conn-test",
    "provider": "aws",
    "status": "connected",
    "regions": ["us-east-2", "eu-west-1", "us-east-2"],
}
NOW = datetime(2026, 12, 12, 10, 30, tzinfo=timezone(timedelta(hours=-5)))


class DiscoveryTests(unittest.TestCase):
    def test_paginates_empty_metric_page_across_regions_and_maps_alarm_health(self):
        ohio = Mock()
        ohio.list_metrics.side_effect = [
            {"Metrics": [], "NextToken": "second"},
            {
                "Metrics": [
                    {"Namespace": "AWS/Lambda", "MetricName": "Errors"},
                    {"Namespace": "AWS/Lambda", "MetricName": "Invocations"},
                    {"Namespace": "AWS/S3", "MetricName": "NumberOfObjects"},
                    {"Namespace": "Custom/App", "MetricName": "Requests"},
                ]
            },
        ]
        ohio.describe_alarms.side_effect = [
            {
                "MetricAlarms": [
                    {"Namespace": "AWS/Lambda", "StateValue": "OK"},
                    {"Namespace": "AWS/S3", "StateValue": "INSUFFICIENT_DATA"},
                ],
                "NextToken": "more-alarms",
            },
            {
                "MetricAlarms": [
                    {
                        "Metrics": [
                            {"MetricStat": {"Metric": {"Namespace": "AWS/Lambda"}}}
                        ],
                        "StateValue": "ALARM",
                    }
                ]
            },
        ]
        ireland = Mock()
        ireland.list_metrics.return_value = {
            "Metrics": [{"Namespace": "AWS/Lambda", "MetricName": "Errors"}]
        }
        ireland.describe_alarms.return_value = {"MetricAlarms": []}
        factory = Mock(side_effect=lambda _connection, region: {
            "us-east-2": ohio,
            "eu-west-1": ireland,
        }[region])
        catalog = SimpleNamespace(
            is_curated_service=lambda key: key == "AWS/Lambda",
            get_service_display_name=lambda key: {
                "AWS/Lambda": "AWS Lambda",
                "AWS/S3": "Amazon S3",
            }[key],
        )

        result = discover(CONNECTED, client_factory=factory, catalog=catalog, now=NOW)

        self.assertEqual([item["id"] for item in result], [
            "conn-test:AWS/Lambda:us-east-2",
            "conn-test:AWS/S3:us-east-2",
            "conn-test:AWS/Lambda:eu-west-1",
        ])
        self.assertEqual([item["health"] for item in result], ["alarm", "warning", "unknown"])
        self.assertEqual([item["curated"] for item in result], [True, False, True])
        self.assertEqual(result[0]["name"], "AWS Lambda")
        self.assertEqual(result[0]["provenance"], {
            "origin": "real",
            "fetchedAt": "2026-12-12T15:30:00Z",
        })
        self.assertEqual(result[0]["connectionId"], "conn-test")
        self.assertEqual(result[0]["provider"], "aws")
        self.assertEqual(result[0]["key"], "AWS/Lambda")
        self.assertNotIn("resourceCount", result[0])
        self.assertEqual(factory.call_count, 2)
        ohio.list_metrics.assert_any_call(RecentlyActive="PT3H", NextToken="second")
        ohio.describe_alarms.assert_any_call(
            AlarmTypes=["MetricAlarm"], NextToken="more-alarms"
        )

    def test_no_active_service_avoids_alarm_call(self):
        client = Mock()
        client.list_metrics.return_value = {
            "Metrics": [{"Namespace": "Custom/App", "MetricName": "Requests"}]
        }
        connection = {**CONNECTED, "regions": ["us-east-2"]}

        self.assertEqual(
            discover(connection, client_factory=lambda *_: client, catalog=SimpleNamespace(), now=NOW),
            [],
        )
        client.describe_alarms.assert_not_called()

    def test_cloudwatch_error_is_not_presented_as_empty_or_healthy(self):
        client = Mock()
        client.list_metrics.side_effect = RuntimeError("simulated CloudWatch failure")
        connection = {**CONNECTED, "regions": ["us-east-2"]}

        with self.assertRaisesRegex(RuntimeError, "CloudWatch list_metrics failed"):
            discover(connection, client_factory=lambda *_: client, now=NOW)

    def test_repeated_page_token_raises_instead_of_looping_forever(self):
        client = Mock()
        client.list_metrics.side_effect = [
            {"Metrics": [], "NextToken": "same"},
            {"Metrics": [], "NextToken": "same"},
        ]
        connection = {**CONNECTED, "regions": ["us-east-2"]}

        with self.assertRaisesRegex(RuntimeError, "pagination token"):
            discover(connection, client_factory=lambda *_: client, now=NOW)

    def test_ambiguous_metric_math_alarm_does_not_mark_both_services(self):
        client = Mock()
        client.list_metrics.return_value = {"Metrics": [
            {"Namespace": "AWS/Lambda", "MetricName": "Errors"},
            {"Namespace": "AWS/SQS", "MetricName": "Messages"}]}
        client.describe_alarms.return_value = {"MetricAlarms": [{
            "StateValue": "ALARM", "Metrics": [
                {"MetricStat": {"Metric": {"Namespace": "AWS/Lambda"}}},
                {"MetricStat": {"Metric": {"Namespace": "AWS/SQS"}}},
            ]}]}
        connection = {**CONNECTED, "regions": ["us-east-2"]}
        result = discover(connection, client_factory=lambda *_: client, now=NOW)
        self.assertEqual([item["health"] for item in result], ["unknown", "unknown"])

    def test_rejects_disconnected_connection_and_naive_clock(self):
        factory = Mock()
        with self.assertRaisesRegex(ValueError, "connected AWS"):
            discover({**CONNECTED, "status": "pending"}, client_factory=factory)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            discover(CONNECTED, client_factory=factory, now=datetime(2026, 12, 12))
        factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
