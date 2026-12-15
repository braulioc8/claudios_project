"""Health from the catalog's suggested thresholds, with simulated CloudWatch answers."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

from backend import catalog
from backend.connectors.aws import health
from backend.connectors.aws.discover import discover

NOW = datetime(2026, 12, 14, 20, 33, 10, tzinfo=timezone.utc)
CONNECTION = {"id": "conn", "provider": "aws", "status": "connected", "regions": ["us-east-2"]}


def cloudwatch(values):
    client = Mock()
    client.get_metric_data.side_effect = lambda **request: {"MetricDataResults": [
        {"Id": q["Id"], "StatusCode": "Complete", "Timestamps": [NOW] if values else [], "Values": values}
        for q in request["MetricDataQueries"]]}
    return client


def check(client, observed, service="AWS/Lambda"):
    return health.check(CONNECTION, "us-east-2", service, observed, client_factory=lambda *_: client,
                        catalog=catalog, now=NOW)


class HealthTests(unittest.TestCase):
    def test_a_crossed_threshold_is_a_warning_and_never_an_alarm(self):
        self.assertEqual(check(cloudwatch([6.0]), {("Errors", ())}), "warning")

    def test_values_under_the_threshold_are_ok(self):
        self.assertEqual(check(cloudwatch([5.0]), {("Errors", ())}), "ok")

    def test_an_active_service_that_published_no_error_is_ok_without_asking(self):
        client = cloudwatch([9.0])
        self.assertEqual(check(client, {("ConsumedReadCapacityUnits", ())}, "AWS/DynamoDB"), "ok")
        client.get_metric_data.assert_not_called()

    def test_a_service_without_suggested_thresholds_is_unknown(self):
        self.assertEqual(check(cloudwatch([9.0]), {("NumberOfObjects", ())}, "AWS/S3"), "unknown")
        self.assertEqual(check(cloudwatch([9.0]), {("CallCount", ())}, "AWS/Usage"), "unknown")

    def test_the_total_replaces_its_parts(self):
        client = cloudwatch([0.0])
        check(client, {("Errors", ()), ("Errors", (("FunctionName", "a"),))})
        self.assertEqual(len(client.get_metric_data.call_args.kwargs["MetricDataQueries"]), 1)

    def test_too_many_resources_are_capped_and_not_called_ok(self):
        client = cloudwatch([0.0])
        observed = {("Errors", (("FunctionName", f"f{i}"),)) for i in range(health.MAX_REFS + 1)}
        self.assertEqual(check(client, observed), "unknown")
        self.assertEqual(len(client.get_metric_data.call_args.kwargs["MetricDataQueries"]), health.MAX_REFS)

    def test_discover_asks_only_for_services_without_alarms(self):
        client = Mock()
        client.list_metrics.return_value = {"Metrics": [
            {"Namespace": "AWS/Lambda", "MetricName": "Errors"},
            {"Namespace": "AWS/SQS", "MetricName": "NumberOfMessagesSent", "Dimensions": [{"Name": "QueueName", "Value": "q"}]}]}
        client.describe_alarms.return_value = {"MetricAlarms": [{"Namespace": "AWS/Lambda", "StateValue": "ALARM"}]}
        asked = Mock(return_value="ok")
        found = discover(CONNECTION, client_factory=lambda *_: client, now=NOW, check_health=asked)
        self.assertEqual([s["health"] for s in found], ["alarm", "ok"])
        asked.assert_called_once_with("us-east-2", "AWS/SQS", {("NumberOfMessagesSent", (("QueueName", "q"),))})


if __name__ == "__main__":
    unittest.main()
