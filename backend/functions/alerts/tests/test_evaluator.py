import copy
import json
from pathlib import Path
import unittest

from backend.functions.alerts.evaluator import (
    METRIC_INGESTION_GRACE,
    build_events,
    evaluate_cost_rule,
    evaluate_rules,
)

ROOT = Path(__file__).resolve().parents[4]


def fixture(name):
    return json.loads((ROOT / "contract" / "fixtures" / name).read_text(encoding="utf-8"))


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.rules = fixture("alert-rules.json")
        self.series = fixture("metrics-query.json")
        self.at = "2026-12-12T18:00:00Z"

    def evaluate(self):
        return evaluate_rules(self.rules, self.series, at=self.at, point_timestamps="end")

    def test_fixtures_preserve_demo_and_report_cost_unavailable(self):
        metric, cost = self.evaluate()
        self.assertEqual((metric["status"], metric["value"]), ("firing", 6))
        self.assertEqual(metric["provenance"]["origin"], "demo")
        self.assertEqual(cost["reason"], "unsupported_target")

    def test_strict_comparisons_and_disabled_rule(self):
        self.rules[0]["threshold"].update(op="lt", value=6)
        self.assertEqual(self.evaluate()[0]["status"], "ok")
        self.rules[0]["threshold"]["value"] = 7
        self.assertEqual(self.evaluate()[0]["status"], "firing")
        self.rules[0]["enabled"] = False
        self.assertEqual(self.evaluate()[0]["status"], "disabled")

    def test_missing_stale_future_and_mismatched_series_are_not_resolved(self):
        self.series[0]["points"] = []
        self.assertEqual(self.evaluate()[0]["reason"], "missing_recent_point")
        self.series[0]["points"] = [{"t": "2026-12-12T17:00:00Z", "v": 0}, {"t": "2026-12-12T18:01:00Z", "v": 0}]
        self.assertEqual(self.evaluate()[0]["reason"], "missing_recent_point")
        self.series[0]["ref"]["region"] = "other"
        self.assertEqual(self.evaluate()[0]["reason"], "missing_series")

    def test_period_and_ambiguity_are_explicit(self):
        self.series[0]["periodSeconds"] = 60
        self.assertEqual(self.evaluate()[0]["reason"], "incompatible_period")
        self.series.append(copy.deepcopy(self.series[0]))
        self.assertEqual(self.evaluate()[0]["reason"], "ambiguous_series")

    def test_invalid_input_does_not_abort_other_rules(self):
        second = copy.deepcopy(self.rules[0])
        second["id"] = "other"
        self.rules = [self.rules[0], second]
        self.rules[0]["threshold"]["value"] = float("nan")
        self.assertEqual([r["status"] for r in self.evaluate()], ["unavailable", "firing"])
        self.rules[0].pop("enabled")
        self.assertEqual(self.evaluate()[0]["reason"], "invalid_enabled")
        self.rules[0]["enabled"] = True
        self.rules[0]["threshold"]["windowMinutes"] = 10 ** 20
        self.assertEqual(self.evaluate()[0]["status"], "unavailable")

    def test_start_timestamp_excludes_incomplete_period(self):
        self.series[0]["points"] = [{"t": self.at, "v": 0}]
        result = evaluate_rules(self.rules, self.series, at=self.at, point_timestamps="start")
        self.assertEqual(result[0]["reason"], "missing_recent_point")

    def test_delayed_complete_bucket_stays_inside_the_metric_window(self):
        rule = copy.deepcopy(self.rules[0])
        rule["threshold"]["windowMinutes"] = 5
        series = copy.deepcopy(self.series[:1])
        series[0]["periodSeconds"] = 300
        # The five-minute bucket ended seven minutes ago; its late publication
        # is still accepted within the two-minute evaluation grace.
        series[0]["points"] = [{"t": "2026-12-12T17:48:00Z", "v": 6}]
        delayed = evaluate_rules([rule], series, at=self.at, point_timestamps="start",
                                 ingestion_delay=METRIC_INGESTION_GRACE)
        self.assertEqual(delayed[0]["status"], "firing")

        without_grace = evaluate_rules([rule], series, at=self.at, point_timestamps="start")
        self.assertEqual(without_grace[0]["reason"], "missing_recent_point")

    def test_invalid_timestamp_is_visible(self):
        self.series[0]["points"] = [{"t": "invalid", "v": 0}]
        self.assertEqual(self.evaluate()[0]["reason"], "invalid_input")

    def test_events_only_on_transitions(self):
        assessments = self.evaluate()
        self.rules[0]["name"] = "AWS errors for alice@example.com"
        events = build_events(self.rules, assessments, {}, at=self.at)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["state"], "firing")
        self.assertIn("demostración", events[0]["message"])
        self.assertNotIn("alice@example.com", events[0]["message"])
        self.assertIn("[redacted]", events[0]["message"])
        self.assertEqual(events, build_events(self.rules, assessments, {}, at=self.at))
        self.assertEqual(build_events(self.rules, assessments, {("rule-1", "demo"): "firing"}, at=self.at), [])
        self.rules[0]["threshold"]["value"] = 6
        resolved = build_events(self.rules, self.evaluate(), {("rule-1", "demo"): "firing"}, at=self.at)
        self.assertEqual(resolved[0]["state"], "resolved")
        self.series[0]["points"] = []
        self.assertEqual(build_events(self.rules, self.evaluate(), {("rule-1", "demo"): "firing"}, at=self.at), [])

    def test_origin_isolated_and_duplicate_ids_rejected(self):
        assessments = self.evaluate()
        events = build_events(self.rules, assessments, {("rule-1", "real"): "firing"}, at=self.at)
        self.assertEqual(events[0]["state"], "firing")
        with self.assertRaises(ValueError):
            build_events(self.rules + [copy.deepcopy(self.rules[0])], assessments, {}, at=self.at)
        with self.assertRaises(ValueError):
            build_events(self.rules, assessments + [copy.deepcopy(assessments[0])], {}, at=self.at)

    def test_cost_rules_sum_month_to_date_and_preserve_conservative_provenance(self):
        rule = copy.deepcopy(self.rules[1])
        rule["threshold"]["value"] = 2
        items = fixture("costs.json")[:4]
        result = evaluate_cost_rule(rule, items, at=self.at)
        self.assertEqual(result["status"], "firing")
        self.assertEqual(result["value"], 2.45)
        self.assertEqual(result["provenance"]["origin"], "demo")
        self.assertEqual(result["provenance"]["fetchedAt"], "2026-12-12T18:00:00Z")

    def test_cost_data_missing_stale_and_forecast_are_not_zero_or_recovery(self):
        rule = copy.deepcopy(self.rules[1])
        self.assertEqual(evaluate_cost_rule(rule, [], at=self.at)["reason"], "missing_cost_data")
        stale = fixture("costs.json")[:1]
        self.assertEqual(evaluate_cost_rule(rule, stale, at="2026-12-13T19:00:01Z")["reason"], "stale_cost_data")
        rule["target"]["scope"] = "forecast-month"
        self.assertEqual(evaluate_cost_rule(rule, stale, at=self.at)["reason"], "cost_forecast_unavailable")

    def test_cost_rule_can_scope_to_connection(self):
        rule = copy.deepcopy(self.rules[1])
        rule["target"]["connectionId"] = "conn-sb-1"
        result = evaluate_cost_rule(rule, fixture("costs.json"), at=self.at)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["value"], 0)
        self.assertEqual(result["provenance"]["origin"], "estimated")

    def test_input_is_not_modified(self):
        before = copy.deepcopy((self.rules, self.series))
        self.evaluate()
        self.assertEqual((self.rules, self.series), before)


if __name__ == "__main__":
    unittest.main()
