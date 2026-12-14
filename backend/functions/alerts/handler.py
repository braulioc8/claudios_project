"""EventBridge entry point for the minute-by-minute alert runtime."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import logging
import os
from typing import Any, Mapping

from .adapters import AccountsCostSource, AccountsMetricSource
from .dynamo import DynamoAlertStore, DynamoRuleSource
from .integration import RuleSnapshot, run_evaluation
from .notifications import dispatch_notifications

log = logging.getLogger(__name__)


class AssessmentLogger:
    def report(self, snapshot: RuleSnapshot, *, status: str, reason: str | None) -> None:
        log.log(logging.WARNING if status in ("error", "unavailable") else logging.INFO,
                "alert rule evaluation result status=%s reason=%s", status, reason or "none",
                extra={"ruleId": snapshot.rule.get("id"), "status": status,
                       "reason": reason or "none"})


@lru_cache(maxsize=1)
def _runtime():
    import boto3
    from botocore.config import Config

    table = os.environ["TABLE_NAME"]
    workspace = os.environ["WORKSPACE"]
    client_config = Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2})
    ddb = boto3.client("dynamodb", config=client_config)
    from backend.functions.api.providers import build_accounts

    accounts = build_accounts(
        boto3=boto3, dynamo=ddb, workspace=workspace, table_name=table,
        cache_table_name=os.environ["CACHE_TABLE_NAME"], base_url=os.environ["API_BASE_URL"],
    )
    return (
        DynamoRuleSource(ddb, table, workspace),
        AccountsMetricSource(accounts),
        AccountsCostSource(accounts),
        DynamoAlertStore(ddb, table),
        boto3.client("sns", config=client_config),
        workspace,
        os.environ["ALERT_TOPIC_ARN"],
    )


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Evaluate configured rules and drain the durable notification outbox.

    Unavailable provider data never resolves an alert, and delivery failures surface
    as failed Lambda invocations so the scheduler/monitoring can observe them.
    """
    raw_time = event.get("time") if isinstance(event, dict) else None
    try:
        if not isinstance(raw_time, str):
            raise ValueError("scheduled event is missing time")
        at = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("event time must include timezone")
        at = at.astimezone(timezone.utc)
    except (ValueError, TypeError):
        log.error("scheduled alert event has invalid time")
        raise RuntimeError("scheduled alert event has invalid time") from None

    rules, metrics, costs, store, sns, workspace, topic_arn = _runtime()
    evaluation_failed = False
    try:
        results = run_evaluation(rules, metrics, store, AssessmentLogger(), at=at.isoformat(), cost_source=costs)
    except Exception:
        log.error("scheduled alert evaluation failed", extra={"reason": "evaluation_error"})
        results = []
        evaluation_failed = True

    notifications = dispatch_notifications(store, sns, scope=workspace, topic_arn=topic_arn, at=at)
    required_counts = ("sent", "suppressed", "deferred", "failed")
    counts_valid = isinstance(notifications, Mapping) and all(
        isinstance(notifications.get(name), int)
        and not isinstance(notifications.get(name), bool)
        and notifications[name] >= 0
        for name in required_counts
    )
    failed = notifications.get("failed") if isinstance(notifications, Mapping) else None
    delivery_failed = not counts_valid or failed > 0
    if delivery_failed:
        log.error("scheduled alert notification delivery failed",
                  extra={"failed": failed if counts_valid else "unknown"})
    if evaluation_failed or delivery_failed:
        # Do not report a successful invocation when evaluation or durable delivery
        # processing failed. Outbox leases and stable evaluation times make retries safe.
        raise RuntimeError("scheduled alert processing failed") from None
    return {"evaluatedRules": len(results), "notifications": notifications}
