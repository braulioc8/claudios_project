from datetime import date, datetime, timezone
import unittest
from unittest.mock import Mock

from backend.functions.alerts.adapters import AccountsCostSource, AccountsMetricSource, InvalidMetricWindow
from backend.functions.alerts.integration import RuleSnapshot


AT = "2026-12-13T20:00:00Z"
REF = {"connectionId": "aws-1", "service": "AWS/Lambda", "metric": "Errors", "stat": "Sum",
       "region": "us-east-2", "dimensions": {"FunctionName": "demo"}}


def snapshot(target, *, window=5):
    return RuleSnapshot({"id": "rule-1", "enabled": True, "target": target,
                         "threshold": {"windowMinutes": window}}, "revision", "demo")


class AccountsMetricSourceTests(unittest.TestCase):
    def test_aws_rule_queries_only_its_connection_and_uses_complete_bucket_starts(self):
        connection = {"id": "aws-1", "provider": "aws", "status": "connected"}
        accounts = Mock()
        accounts.connections.return_value = [connection, {"id": "aws-2", "provider": "aws"}]
        accounts.query.return_value = [{"ref": REF, "periodSeconds": 300, "points": []}]

        result, convention = AccountsMetricSource(accounts).query(snapshot({"kind": "metric", "ref": REF}), at=AT)

        self.assertEqual(convention, "start")
        self.assertEqual(result, accounts.query.return_value)
        args = accounts.query.call_args.args
        self.assertEqual(args[0], [connection])
        self.assertEqual(args[1], [REF])
        self.assertEqual(args[2], datetime(2026, 12, 13, 19, 53, tzinfo=timezone.utc))
        self.assertEqual(args[3], datetime(2026, 12, 13, 19, 58, tzinfo=timezone.utc))
        self.assertEqual(args[4], 300)

    def test_firebase_uses_bucket_end_times(self):
        connection = {"id": "firebase-1", "provider": "firebase"}
        ref = {**REF, "connectionId": "firebase-1", "service": "firebase/functions"}
        accounts = Mock()
        accounts.connections.return_value = [connection]
        accounts.query.return_value = [{"ref": ref}]

        _, convention = AccountsMetricSource(accounts).query(snapshot({"kind": "metric", "ref": ref}), at=AT)

        self.assertEqual(convention, "end")

    def test_supabase_snapshot_is_unavailable_for_windowed_rules(self):
        connection = {"id": "supabase-1", "provider": "supabase"}
        ref = {**REF, "connectionId": "supabase-1", "service": "supabase/database"}
        accounts = Mock()
        accounts.connections.return_value = [connection]

        result = AccountsMetricSource(accounts).query(snapshot({"kind": "metric", "ref": ref}), at=AT)

        self.assertEqual(result, ([], "end"))
        accounts.query.assert_not_called()

    def test_invalid_or_oversized_metric_windows_fail_before_provider_query(self):
        accounts = Mock()
        source = AccountsMetricSource(accounts)
        for window in (0, 1501, True, 1.5):
            with self.subTest(window=window), self.assertRaises(InvalidMetricWindow):
                source.query(snapshot({"kind": "metric", "ref": REF}, window=window), at=AT)
        accounts.connections.assert_not_called()
        accounts.query.assert_not_called()

    def test_maximum_metric_window_is_allowed(self):
        connection = {"id": "aws-1", "provider": "aws", "status": "connected"}
        accounts = Mock()
        accounts.connections.return_value = [connection]
        accounts.query.return_value = [{"ref": REF}]

        result, convention = AccountsMetricSource(accounts).query(
            snapshot({"kind": "metric", "ref": REF}, window=1500), at=AT)

        self.assertEqual((result, convention), (accounts.query.return_value, "start"))
        self.assertEqual(accounts.query.call_args.args[4], 90000)

    def test_removed_connection_is_unavailable_and_does_not_query_other_accounts(self):
        accounts = Mock()
        accounts.connections.return_value = [{"id": "aws-2", "provider": "aws"}]

        result = AccountsMetricSource(accounts).query(snapshot({"kind": "metric", "ref": REF}), at=AT)

        self.assertEqual(result, ([], "end"))
        accounts.query.assert_not_called()


class AccountsCostSourceTests(unittest.TestCase):
    def test_month_to_date_cost_queries_selected_connection(self):
        first = {"id": "aws-1", "provider": "aws"}
        selected = {"id": "aws-2", "provider": "aws"}
        accounts = Mock()
        accounts.connections.return_value = [first, selected]
        expected = [{"connectionId": "aws-2", "amountUsd": 12.0}]
        accounts.costs.return_value = expected
        rule = snapshot({"kind": "cost", "scope": "month-to-date", "connectionId": "aws-2"})

        result = AccountsCostSource(accounts).query(rule, at=AT)

        self.assertEqual(result, expected)
        accounts.costs.assert_called_once_with([selected], date(2026, 12, 1), date(2026, 12, 13))

    def test_forecast_and_missing_connection_do_not_query_costs(self):
        accounts = Mock()
        accounts.connections.return_value = []
        source = AccountsCostSource(accounts)

        self.assertEqual(source.query(snapshot({"kind": "cost", "scope": "forecast-month"}), at=AT), [])
        self.assertEqual(source.query(snapshot({"kind": "cost", "scope": "month-to-date"}), at=AT), [])
        accounts.costs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
