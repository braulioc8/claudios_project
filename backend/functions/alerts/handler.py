"""EventBridge entry point for the minute-by-minute alert runtime."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import logging
import os
from typing import Any, Mapping, Sequence

from .dynamo import DynamoAlertStore, DynamoRuleSource
from .integration import RuleSnapshot, run_evaluation
from .notifications import dispatch_notifications

log = logging.getLogger(__name__)


class ConnectorPending:
    """Fail closed until #12 supplies authorized connection-backed data sources."""

    def query(self, snapshot: RuleSnapshot, *, at: str):
        return [], "end"


class CostConnectorPending:
    """The AWS Cost Explorer connector exists, but #12 has not wired connections into this Lambda."""

    def query(self, snapshot: RuleSnapshot, *, at: str) -> Sequence[Mapping[str, Any]]:
        return []


class AssessmentLogger:
    def report(self, snapshot: RuleSnapshot, *, status: str, reason: str | None) -> None:
        log.log(logging.WARNING if status in ("error", "unavailable") else logging.INFO,
                "alert rule evaluation result",
                extra={"ruleId": snapshot.rule.get("id"), "status": status,
                       "reason": reason or "none"})


@lru_cache(maxsize=1)
def _runtime():
    import boto3

    table = os.environ["TABLE_NAME"]
    workspace = os.environ["WORKSPACE"]
    ddb = boto3.client("dynamodb")
    return (
        DynamoRuleSource(ddb, table, workspace),
        ConnectorPending(),
        CostConnectorPending(),
        DynamoAlertStore(ddb, table),
        boto3.client("sns"),
        workspace,
        os.environ["ALERT_TOPIC_ARN"],
    )


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Evaluate configured rules and drain the durable notification outbox.

    The provider adapter is deliberately fail-closed until the connection store and
    AssumeRole wiring from #12 is available; unavailable data never resolves alerts.
    """
    raw_time = event.get("time") if isinstance(event, dict) else None
    try:
        at = datetime.fromisoformat(raw_time.replace("Z", "+00:00")) if isinstance(raw_time, str) else datetime.now(timezone.utc)
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("event time must include timezone")
        at = at.astimezone(timezone.utc)
    except (ValueError, TypeError):
        log.error("scheduled alert event has invalid time")
        at = datetime.now(timezone.utc)

    rules, metrics, costs, store, sns, workspace, topic_arn = _runtime()
    evaluation_failed = False
    try:
        results = run_evaluation(rules, metrics, store, AssessmentLogger(), at=at.isoformat(), cost_source=costs)
    except Exception:
        log.error("scheduled alert evaluation failed", extra={"reason": "evaluation_error"})
        results = []
        evaluation_failed = True

    notifications = dispatch_notifications(store, sns, scope=workspace, topic_arn=topic_arn, at=at)
    if evaluation_failed:
        # Mark the invocation as failed so EventBridge can retry this logical tick.
        # Persisted state revisions make a retry safe when some rules already committed.
        raise RuntimeError("scheduled alert evaluation failed") from None
    return {"evaluatedRules": len(results), "notifications": notifications}
