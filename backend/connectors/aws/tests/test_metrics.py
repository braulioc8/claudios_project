"""Contract-oriented tests using simulated CloudWatch responses."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from backend.connectors.aws.metrics import list_service_metrics, query


CONNECTION = {"id": "conn-example", "provider": "aws", "status": "connected",
              "regions": ["us-east-2", "us-west-2"]}


class FakeCatalog:
    def build_metric_descriptor(self, connection_id, service_key, metric_name, *, dimensions, region, stat=None):
        curated = metric_name == "Errors"
        return {"ref": {"connectionId": connection_id, "service": service_key,
                        "metric": metric_name, "stat": stat or ("Sum" if curated else "Average"),
                        "dimensions": dimensions, "region": region},
                "label": "Errores" if curated else metric_name,
                "unit": "Count" if curated else "None", "curated": curated}

    def sort_descriptors(self, descriptors, service_key):
        return sorted(descriptors, key=lambda item: (not item["curated"], item["ref"]["metric"]))


class TestListServiceMetrics(unittest.TestCase):
    def test_paginates_empty_page_and_lists_only_observed_with_curated_first(self):
        client = Mock()
        client.list_metrics.side_effect = [
            {"Metrics": [], "NextToken": "next"},
            {"Metrics": [
                {"Namespace": "AWS/Lambda", "MetricName": "Invocations", "Dimensions": []},
                {"Namespace": "AWS/Lambda", "MetricName": "Errors",
                 "Dimensions": [{"Name": "FunctionName", "Value": "example"}]},
                {"Namespace": "AWS/Lambda", "MetricName": "Errors",
                 "Dimensions": [{"Name": "FunctionName", "Value": "example"}]},
            ]},
        ]
        result = list_service_metrics(CONNECTION, "conn-example:AWS/Lambda:us-east-2",
                                      client_factory=lambda connection, region: client, catalog=FakeCatalog())
        self.assertEqual([item["ref"]["metric"] for item in result], ["Errors", "Invocations"])
        self.assertEqual(result[0]["ref"]["dimensions"], {"FunctionName": "example"})
        self.assertEqual(result[0]["unit"], "Count")
        client.list_metrics.assert_any_call(RecentlyActive="PT3H", Namespace="AWS/Lambda", NextToken="next")

    def test_rejects_service_from_another_connection_or_region(self):
        for service_id in ("other:AWS/Lambda:us-east-2", "conn-example:AWS/Lambda:eu-west-1"):
            with self.subTest(service_id=service_id), self.assertRaises(ValueError):
                list_service_metrics(CONNECTION, service_id,
                                     client_factory=lambda connection, region: None)

    def test_sanitizes_provider_error(self):
        client = Mock()
        client.list_metrics.side_effect = RuntimeError("sensitive request details")
        with self.assertRaisesRegex(RuntimeError, "CloudWatch ListMetrics failed") as raised:
            list_service_metrics(CONNECTION, "conn-example:AWS/Lambda:us-east-2",
                                 client_factory=lambda *_: client)
        self.assertNotIn("sensitive", str(raised.exception))


class TestQuery(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        self.end = self.start + timedelta(minutes=10)
        self.ref = {"connectionId": "conn-example", "service": "AWS/Lambda",
                    "metric": "Errors", "stat": "Sum", "region": "us-east-2",
                    "dimensions": {"FunctionName": "example"}}

    def run_query(self, refs, clients, **kwargs):
        return query(refs, self.start, self.end, connections={CONNECTION["id"]: CONNECTION},
                     client_factory=lambda connection, region: clients[region],
                     catalog=FakeCatalog(), now=self.end, **kwargs)

    def test_groups_by_region_paginates_sorts_points_and_preserves_ref_order(self):
        east, west = Mock(), Mock()
        east.get_metric_data.side_effect = [
            {"MetricDataResults": [{"Id": "m0", "StatusCode": "PartialData",
                                    "Timestamps": [self.start + timedelta(minutes=5)], "Values": [2.0]}],
             "NextToken": "more"},
            {"MetricDataResults": [{"Id": "m0", "StatusCode": "Complete",
                                    "Timestamps": [self.start], "Values": [1.0]}]},
        ]
        west.get_metric_data.return_value = {"MetricDataResults": [
            {"Id": "m1", "StatusCode": "Complete", "Timestamps": [], "Values": []}]}
        west_ref = {**self.ref, "region": "us-west-2"}
        result = self.run_query([self.ref, west_ref], {"us-east-2": east, "us-west-2": west})
        self.assertEqual([item["ref"] for item in result], [self.ref, west_ref])
        self.assertEqual(result[0]["points"], [
            {"t": "2026-12-12T10:00:00Z", "v": 1.0},
            {"t": "2026-12-12T10:05:00Z", "v": 2.0},
        ])
        self.assertEqual(result[1]["points"], [])
        self.assertEqual(result[0]["provenance"], {"origin": "real", "fetchedAt": "2026-12-12T10:10:00Z"})
        first_call = east.get_metric_data.call_args_list[0].kwargs
        self.assertEqual(first_call["ScanBy"], "TimestampAscending")
        self.assertEqual(first_call["MetricDataQueries"][0]["MetricStat"]["Metric"]["Dimensions"],
                         [{"Name": "FunctionName", "Value": "example"}])
        self.assertEqual(east.get_metric_data.call_args_list[1].kwargs["NextToken"], "more")

    def test_forwards_requested_statistic_to_catalog_descriptor(self):
        class RecordingCatalog(FakeCatalog):
            def build_metric_descriptor(self, connection_id, service_key, metric_name, *,
                                        dimensions, region, stat=None):
                self.received_stat = stat
                return super().build_metric_descriptor(connection_id, service_key, metric_name,
                                                       dimensions=dimensions, region=region, stat=stat)

        client = Mock()
        client.get_metric_data.return_value = {"MetricDataResults": [
            {"Id": "m0", "StatusCode": "Complete", "Timestamps": [], "Values": []}]}
        catalog = RecordingCatalog()
        query([{**self.ref, "stat": "Average"}], self.start, self.end,
              connections={CONNECTION["id"]: CONNECTION},
              client_factory=lambda *_: client, catalog=catalog, now=self.end)
        self.assertEqual(catalog.received_stat, "Average")

    def test_rejects_incomplete_result_without_claiming_real_complete_series(self):
        client = Mock()
        client.get_metric_data.return_value = {"MetricDataResults": [
            {"Id": "m0", "StatusCode": "PartialData", "Timestamps": [], "Values": []}]}
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.run_query([self.ref], {"us-east-2": client})

    def test_rejects_partial_id_not_completed_on_later_page(self):
        client = Mock()
        client.get_metric_data.side_effect = [
            {"MetricDataResults": [{"Id": "m0", "StatusCode": "PartialData",
                                    "Timestamps": [], "Values": []},
                                   {"Id": "m1", "StatusCode": "Complete",
                                    "Timestamps": [], "Values": []}], "NextToken": "next"},
            {"MetricDataResults": [{"Id": "m1", "StatusCode": "Complete",
                                    "Timestamps": [], "Values": []}]},
        ]
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.run_query([self.ref, self.ref], {"us-east-2": client})

    def test_rejects_missing_status_and_repeated_pagination_token(self):
        client = Mock()
        client.get_metric_data.return_value = {"MetricDataResults": [
            {"Id": "m0", "Timestamps": [], "Values": []}]}
        with self.assertRaisesRegex(RuntimeError, "did not complete"):
            self.run_query([self.ref], {"us-east-2": client})
        client.get_metric_data.return_value = {"MetricDataResults": [], "NextToken": "same"}
        with self.assertRaisesRegex(RuntimeError, "pagination token"):
            self.run_query([self.ref], {"us-east-2": client})

    def test_rejects_metric_result_messages(self):
        client = Mock()
        client.get_metric_data.return_value = {"MetricDataResults": [
            {"Id": "m0", "StatusCode": "Complete", "Timestamps": [], "Values": [],
             "Messages": [{"Code": "warning", "Value": "not complete"}]}]}
        with self.assertRaisesRegex(RuntimeError, "returned messages"):
            self.run_query([self.ref], {"us-east-2": client})

    def test_rejects_foreign_region_and_ambiguous_default(self):
        client = Mock()
        for ref in ({**self.ref, "region": "eu-west-1"}, {key: value for key, value in self.ref.items() if key != "region"}):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.run_query([ref], {"us-east-2": client})
        client.get_metric_data.assert_not_called()

    def test_rejects_invalid_range_and_period(self):
        with self.assertRaises(ValueError):
            self.run_query([self.ref], {"us-east-2": Mock()}, period_seconds=30)
        with self.assertRaises(ValueError):
            query([self.ref], self.end, self.start,
                  connections={CONNECTION["id"]: CONNECTION}, client_factory=lambda *_: Mock())


if __name__ == "__main__":
    unittest.main()
