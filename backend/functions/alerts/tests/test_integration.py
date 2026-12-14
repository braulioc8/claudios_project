import copy
import json
from pathlib import Path
import unittest

from backend.functions.alerts.integration import RuleSnapshot, StateSnapshot, run_evaluation

ROOT = Path(__file__).resolve().parents[4]
AT = "2026-12-12T18:00:00Z"


def fixture(name):
    return json.loads((ROOT / "contract" / "fixtures" / name).read_text(encoding="utf-8"))


class Rules:
    def __init__(self, rules):
        self.items = [RuleSnapshot(rule, "v1", "workspace-a") for rule in rules]

    def list_rules(self):
        return self.items


class Metrics:
    def __init__(self):
        self.series = fixture("metrics-query.json")
        self.fail = False

    def query(self, snapshot, *, at):
        if self.fail:
            raise RuntimeError("provider unavailable")
        return self.series, "end"


class Costs:
    def __init__(self):
        self.items = fixture("costs.json")
        self.fail = False

    def query(self, snapshot, *, at):
        if self.fail:
            raise RuntimeError("cost provider unavailable")
        return self.items


class Store:
    def __init__(self):
        self.states = {}
        self.outbox = []
        self.fail = False

    def read_state(self, scope, rule_id, origin):
        return self.states.get((scope, rule_id, origin), StateSnapshot(None, None, None, None))

    def commit_evaluation(self, *, rule, origin, expected_state, assessment, evaluated_at, events):
        if self.fail:
            raise RuntimeError("conditional write failed")
        key = (rule.scope, rule.rule["id"], origin)
        if self.read_state(*key) != expected_state:
            raise RuntimeError("state changed")
        self.states[key] = StateSnapshot(assessment["status"], "new", evaluated_at, rule.revision)
        self.outbox.extend(copy.deepcopy(events))


class Reporter:
    def __init__(self):
        self.signals = []

    def report(self, snapshot, *, status, reason):
        self.signals.append((snapshot.scope, snapshot.rule.get("id"), status, reason))


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.rules = Rules(fixture("alert-rules.json"))
        self.metrics = Metrics()
        self.store = Store()
        self.reporter = Reporter()

    def run_cycle(self, at=AT):
        return run_evaluation(self.rules, self.metrics, self.store, self.reporter, at=at)

    def test_transition_replay_recovery_and_unavailable(self):
        results = self.run_cycle()
        self.assertEqual([r["status"] for r in results], ["firing", "unavailable"])
        self.assertEqual(len(self.store.outbox), 1)
        self.run_cycle()
        self.assertEqual(len(self.store.outbox), 1)
        self.metrics.series[0]["points"] = []
        self.run_cycle("2026-12-12T18:01:00Z")
        self.assertEqual(self.store.read_state("workspace-a", "rule-1", "demo").state, "firing")
        self.metrics.series[0]["points"] = [{"t": "2026-12-12T17:59:00Z", "v": 0}]
        self.run_cycle("2026-12-12T18:01:00Z")
        self.assertEqual([e["state"] for e in self.store.outbox], ["firing", "resolved"])

    def test_failed_adapters_propagate(self):
        self.metrics.fail = True
        with self.assertRaises(RuntimeError):
            self.run_cycle()
        self.metrics.fail = False
        self.store.fail = True
        with self.assertRaises(RuntimeError):
            self.run_cycle()
        self.assertEqual(self.store.outbox, [])
        self.store.fail = False
        self.run_cycle()
        self.assertEqual(len(self.store.outbox), 1)

    def test_old_run_does_not_overwrite_and_duplicate_ids_fail(self):
        self.run_cycle()
        self.run_cycle("2026-12-12T17:59:00Z")
        self.assertEqual(len(self.store.outbox), 1)
        self.rules.items.append(self.rules.items[0])
        with self.assertRaises(ValueError):
            self.run_cycle()

    def test_one_failure_does_not_prevent_another_rule_and_is_reported(self):
        second = copy.deepcopy(self.rules.items[0].rule)
        second["id"] = "other"
        self.rules.items = [self.rules.items[0], RuleSnapshot(second, "v1", "workspace-a")]
        original = self.metrics.query
        def query(snapshot, *, at):
            if snapshot.rule["id"] == "rule-1":
                raise RuntimeError("provider failed")
            return original(snapshot, at=at)
        self.metrics.query = query
        with self.assertRaises(RuntimeError):
            self.run_cycle()
        self.assertEqual(len(self.store.outbox), 1)
        self.assertEqual(self.store.outbox[0]["ruleId"], "other")
        self.assertIn(("workspace-a", "rule-1", "error", "evaluation_failed"), self.reporter.signals)

    def test_scope_is_passed_to_authorizing_metric_adapter(self):
        second = RuleSnapshot(copy.deepcopy(self.rules.items[0].rule), "v1", "workspace-b")
        self.rules.items = [self.rules.items[0], second]
        original = self.metrics.query
        def query(snapshot, *, at):
            if snapshot.scope != "workspace-a":
                raise PermissionError("connection does not belong to workspace")
            return original(snapshot, at=at)
        self.metrics.query = query
        with self.assertRaises(RuntimeError):
            self.run_cycle()
        self.assertEqual(len(self.store.outbox), 1)
        self.assertIsNone(self.store.read_state("workspace-b", "rule-1", "demo").state)

    def test_rule_revision_starts_a_new_condition(self):
        self.run_cycle()
        original = self.rules.items[0]
        self.rules.items[0] = RuleSnapshot(original.rule, "v2", original.scope)
        self.run_cycle("2026-12-12T18:01:00Z")
        self.assertEqual([event["state"] for event in self.store.outbox], ["firing", "firing"])

    def test_rule_revision_change_at_same_logical_time_is_not_skipped(self):
        self.run_cycle()
        original = self.rules.items[0]
        self.rules.items[0] = RuleSnapshot(original.rule, "v2", original.scope)
        self.run_cycle(AT)
        self.assertEqual([event["state"] for event in self.store.outbox], ["firing", "firing"])
        self.assertEqual(self.store.read_state("workspace-a", "rule-1", "demo").rule_revision, "v2")

    def test_scope_separates_events(self):
        second = RuleSnapshot(copy.deepcopy(self.rules.items[0].rule), "v1", "workspace-b")
        self.rules.items.append(second)
        self.run_cycle()
        self.assertEqual(len(self.store.outbox), 2)
        self.assertNotEqual(self.store.outbox[0]["id"], self.store.outbox[1]["id"])

    def test_month_to_date_costs_create_one_transition_with_usd_message(self):
        rule = copy.deepcopy(self.rules.items[1].rule)
        rule["threshold"]["value"] = 2
        self.rules.items = [RuleSnapshot(rule, "v1", "workspace-a")]
        costs = Costs()
        results = run_evaluation(self.rules, self.metrics, self.store, self.reporter,
                                 at=AT, cost_source=costs)
        self.assertEqual(results[0]["status"], "firing")
        self.assertEqual(results[0]["provenance"]["origin"], "demo")
        self.assertEqual(len(self.store.outbox), 1)
        self.assertIn("2.47 USD", self.store.outbox[0]["message"])
        run_evaluation(self.rules, self.metrics, self.store, self.reporter,
                       at=AT, cost_source=costs)
        self.assertEqual(len(self.store.outbox), 1)


if __name__ == "__main__":
    unittest.main()
