"""Orchestrate one scheduled alert evaluation with injected adapters.

The adapters are interfaces, not implementations of AWS resources. The caller
must retry failures with the same logical time. No credentials or recipients
are logged here.
"""
from dataclasses import dataclass
import json
from typing import Any, Mapping, Protocol, Sequence

from .evaluator import METRIC_INGESTION_GRACE, _time, build_events, evaluate_cost_rule, evaluate_rules


@dataclass(frozen=True)
class RuleSnapshot:
    rule: Mapping[str, Any]
    revision: str
    scope: str
    condition_payload: str | None = None


@dataclass(frozen=True)
class StateSnapshot:
    state: str | None
    revision: str | None
    evaluated_at: str | None
    rule_revision: str | None


class RuleSource(Protocol):
    def list_rules(self) -> Sequence[RuleSnapshot]: ...


class MetricSource(Protocol):
    def query(self, snapshot: RuleSnapshot, *, at: str) -> tuple[Sequence[Mapping[str, Any]], str]:
        """Authorize the snapshot scope before querying; return series and timestamp convention."""
        ...


class CostSource(Protocol):
    def query(self, snapshot: RuleSnapshot, *, at: str) -> Sequence[Mapping[str, Any]]:
        """Return normalized CostItems authorized for the snapshot scope."""
        ...


class AlertStore(Protocol):
    def read_state(self, scope: str, rule_id: str, origin: str) -> StateSnapshot: ...

    def commit_evaluation(self, *, rule: RuleSnapshot, origin: str,
                          expected_state: StateSnapshot, assessment: Mapping[str, Any],
                          evaluated_at: str, events: Sequence[Mapping[str, Any]]) -> None:
        """Atomically verify rule and state revisions, then store state and events.

        Transitions must also be inserted into a durable notification outbox
        in the same transaction. A failed condition raises an exception; no
        partial write or silent conflict is permitted. Adapters must persist
        the rule's notification destinations safely with any outbox entry.
        """
        ...


class AssessmentReporter(Protocol):
    def report(self, snapshot: RuleSnapshot, *, status: str, reason: str | None) -> None:
        """Record a durable or monitored signal without logging secrets or metric values."""
        ...


def run_evaluation(rule_source: RuleSource, metric_source: MetricSource,
                   store: AlertStore, reporter: AssessmentReporter, *, at: str,
                   cost_source: CostSource | None = None) -> list[dict[str, Any]]:
    """Evaluate snapshots at a caller-supplied stable time and persist outcomes.

    Failures propagate so the scheduler can retry; already committed rules are
    skipped on replay. Unavailable rules do not alter a previous alert state.
    """
    now = _time(at)
    snapshots = list(rule_source.list_rules())
    if any(not entry.scope or not entry.revision for entry in snapshots):
        raise ValueError("missing rule scope or revision")
    ids = [(entry.scope, entry.rule.get("id")) for entry in snapshots if entry.rule.get("id")]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule IDs")
    results = []
    failures = 0
    for snapshot in snapshots:
        try:
            assessment = _run_rule(snapshot, metric_source, store, at=at, now=now,
                                   cost_source=cost_source)
        except Exception:
            reporter.report(snapshot, status="error", reason="evaluation_failed")
            failures += 1
            continue
        reporter.report(snapshot, status=assessment["status"], reason=assessment.get("reason"))
        results.append({"scope": snapshot.scope, "ruleRevision": snapshot.revision, **assessment})
    if failures:
        raise RuntimeError(f"{failures} alert rule evaluations failed; see monitored reports")
    return results


def _run_rule(snapshot, metric_source, store, *, at, now, cost_source=None):
    rule = snapshot.rule
    if rule.get("enabled") is True and rule.get("target", {}).get("kind") == "metric":
        series, point_timestamps = metric_source.query(snapshot, at=at)
        assessment = evaluate_rules([rule], series, at=at, point_timestamps=point_timestamps,
                                    ingestion_delay=METRIC_INGESTION_GRACE)[0]
    elif rule.get("target", {}).get("kind") == "cost":
        costs = cost_source.query(snapshot, at=at) if rule.get("enabled") is True and cost_source else None
        assessment = evaluate_cost_rule(rule, costs, at=at)
    else:
        assessment = evaluate_rules([rule], [], at=at, point_timestamps="end")[0]
    if assessment["status"] not in ("firing", "ok"):
        return assessment
    rule_id = assessment["ruleId"]
    origin = assessment["provenance"]["origin"]
    previous = store.read_state(snapshot.scope, rule_id, origin)
    if previous.state not in (None, "firing", "ok"):
        raise ValueError("invalid stored state")
    if (previous.rule_revision == snapshot.revision and previous.evaluated_at is not None
            and _time(previous.evaluated_at) >= now):
        return assessment
    prior_state = previous.state if previous.rule_revision == snapshot.revision else None
    states = {(rule_id, origin): prior_state}
    event_scope = json.dumps([snapshot.scope, snapshot.revision], separators=(",", ":"))
    events = build_events([rule], [assessment], states, at=at, scope=event_scope)
    store.commit_evaluation(rule=snapshot, origin=origin, expected_state=previous,
                            assessment=assessment, evaluated_at=at, events=events)
    return assessment
