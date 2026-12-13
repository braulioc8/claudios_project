import copy
import json
from pathlib import Path
import unittest

from backend.functions.alerts.evaluator import build_events

from backend.functions.alerts.evaluator import evaluate_rules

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

    def test_invalid_timestamp_is_visible(self):
        self.series[0]["points"] = [{"t": "invalid", "v": 0}]
        self.assertEqual(self.evaluate()[0]["reason"], "invalid_input")

    def test_events_only_on_transitions(self):
        assessments = self.evaluate()
        events = build_events(self.rules, assessments, {}, at=self.at)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["state"], "firing")
        self.assertIn("demostración", events[0]["message"])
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

    def test_input_is_not_modified(self):
        before = copy.deepcopy((self.rules, self.series))
        self.evaluate()
        self.assertEqual((self.rules, self.series), before)


if __name__ == "__main__":
    unittest.main()
