"""Real provider adapters for scheduled metric and cost alert evaluation."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping

from .evaluator import METRIC_INGESTION_GRACE
from .integration import RuleSnapshot


MAX_ALERT_WINDOW_MINUTES = 1500


class InvalidMetricWindow(ValueError):
    """An alert metric window is outside the supported provider-query range."""


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("alert evaluation time must include a timezone")
    return parsed.astimezone(timezone.utc)


class AccountsMetricSource:
    """Query the exact connected account referenced by a metric alert rule."""

    def __init__(self, accounts: Any) -> None:
        self._accounts = accounts

    def query(self, snapshot: RuleSnapshot, *, at: str):
        target = snapshot.rule.get("target")
        ref = target.get("ref") if isinstance(target, Mapping) else None
        if not isinstance(ref, Mapping):
            return [], "end"
        threshold = snapshot.rule.get("threshold")
        window = threshold.get("windowMinutes") if isinstance(threshold, Mapping) else None
        if type(window) is not int or not 1 <= window <= MAX_ALERT_WINDOW_MINUTES:
            raise InvalidMetricWindow("alert metric window must be between 1 and 1500 minutes")

        connection_id = ref.get("connectionId")
        connections = self._accounts.connections()
        connection = next((item for item in connections if item.get("id") == connection_id), None)
        if connection is None:
            # A removed connection is an unavailable reading, never a healthy one.
            return [], "end"
        provider = connection.get("provider")
        if provider == "supabase":
            # Its current Prometheus scrape is a point-in-time sample, not a complete
            # aggregation window, so it cannot safely satisfy a windowed alert rule.
            return [], "end"
        if provider not in ("aws", "firebase"):
            return [], "end"

        # Query a window ending two minutes ago so late provider buckets are not
        # skipped by the next scheduled evaluation.
        end = _utc(at) - METRIC_INGESTION_GRACE
        start = end - timedelta(minutes=window)
        series = self._accounts.query([connection], [dict(ref)], start, end, window * 60)
        # CloudWatch datapoints identify the bucket start; Cloud Monitoring returns
        # bucket endTime. The evaluator checks completeness using this convention.
        return series, "start" if provider == "aws" else "end"


class AccountsCostSource:
    """Read current-month provider costs for the selected connection or workspace."""

    def __init__(self, accounts: Any) -> None:
        self._accounts = accounts

    def query(self, snapshot: RuleSnapshot, *, at: str):
        target = snapshot.rule.get("target")
        if not isinstance(target, Mapping) or target.get("scope") != "month-to-date":
            return []
        moment = _utc(at)
        connections = self._accounts.connections()
        connection_id = target.get("connectionId")
        if connection_id is not None:
            connections = [item for item in connections if item.get("id") == connection_id]
        if not connections:
            return []
        return self._accounts.costs(connections, date(moment.year, moment.month, 1), moment.date())
