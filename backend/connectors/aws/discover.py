"""Discover active AWS services from CloudWatch without changing customer resources."""

from __future__ import annotations

import importlib
import importlib.util
from datetime import datetime, timezone
from typing import Any, Callable


def _catalog_or_none(catalog: Any | None) -> Any | None:
    if catalog is not None:
        return catalog
    if importlib.util.find_spec("backend.catalog") is None:
        return None
    return importlib.import_module("backend.catalog")


def _utc_timestamp(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _pages(client: Any, method: str, initial_args: dict[str, Any]):
    """Consume every token, including after a page with no matching metrics."""
    seen_tokens: set[str] = set()
    token: str | None = None
    while True:
        args = dict(initial_args)
        if token is not None:
            args["NextToken"] = token
        try:
            response = getattr(client, method)(**args)
        except Exception:
            raise RuntimeError(f"CloudWatch {method} failed") from None
        yield response
        token = response.get("NextToken")
        if not token:
            return
        if token in seen_tokens:
            raise RuntimeError(f"CloudWatch {method} repeated a pagination token")
        seen_tokens.add(token)


def _alarm_namespaces(alarm: dict[str, Any]) -> set[str]:
    namespaces = set()
    direct = alarm.get("Namespace")
    if isinstance(direct, str) and direct.startswith("AWS/"):
        namespaces.add(direct)
    for query in alarm.get("Metrics", []):
        namespace = query.get("MetricStat", {}).get("Metric", {}).get("Namespace")
        if isinstance(namespace, str) and namespace.startswith("AWS/"):
            namespaces.add(namespace)
    # A metric-math alarm that spans services cannot identify the unhealthy one.
    return namespaces if len(namespaces) == 1 else set()


def _health(states: set[str]) -> str:
    if "ALARM" in states:
        return "alarm"
    if "INSUFFICIENT_DATA" in states:
        return "warning"
    if "OK" in states:
        return "ok"
    return "unknown"


def discover(
    connection: dict[str, Any],
    *,
    client_factory: Callable[[dict[str, Any], str], Any],
    catalog: Any | None = None,
    now: datetime | None = None,
    check_health: Callable[[str, str, set[Any]], str] | None = None,
) -> list[dict[str, Any]]:
    """Return contract Services for recently active AWS namespaces in each region.

    Health comes from the account's CloudWatch alarms. `check_health(region, namespace, metrics)` answers for the
    services without one; unset, their health is unknown.

    The factory must create an authorized CloudWatch client for this connection and
    region. The caller owns role assumption and credential lifetime (#20).
    """
    if connection.get("provider") != "aws" or connection.get("status") != "connected":
        raise ValueError("connection must be a connected AWS connection")
    connection_id = connection.get("id")
    regions = connection.get("regions")
    if not isinstance(connection_id, str) or not connection_id:
        raise ValueError("connection.id is required")
    if not isinstance(regions, list) or not regions or any(
        not isinstance(region, str) or not region for region in regions
    ):
        raise ValueError("connection.regions must be a nonempty list of region names")

    catalog = _catalog_or_none(catalog)
    fetched_at = _utc_timestamp(now)
    services: list[dict[str, Any]] = []
    for region in dict.fromkeys(regions):
        client = client_factory(connection, region)
        namespaces: dict[str, set[Any]] = {}
        for page in _pages(client, "list_metrics", {"RecentlyActive": "PT3H"}):
            for metric in page.get("Metrics", []):
                if not isinstance(metric, dict) or not isinstance(metric.get("MetricName"), str):
                    raise RuntimeError("CloudWatch ListMetrics returned an invalid metric")
                namespace = metric.get("Namespace")
                if isinstance(namespace, str) and namespace.startswith("AWS/"):
                    dimensions = tuple(sorted((d["Name"], d["Value"]) for d in metric.get("Dimensions", [])))
                    namespaces.setdefault(namespace, set()).add((metric["MetricName"], dimensions))
        if not namespaces:
            continue

        states_by_namespace: dict[str, set[str]] = {key: set() for key in namespaces}
        for page in _pages(client, "describe_alarms", {"AlarmTypes": ["MetricAlarm"]}):
            for alarm in page.get("MetricAlarms", []):
                for namespace in _alarm_namespaces(alarm) & namespaces.keys():
                    state = alarm.get("StateValue")
                    if isinstance(state, str):
                        states_by_namespace[namespace].add(state)

        for namespace in sorted(namespaces):
            curated = bool(catalog and catalog.is_curated_service(namespace))
            name = (
                catalog.get_service_display_name(namespace)
                if catalog
                else namespace.split("/", 1)[1]
            )
            health = _health(states_by_namespace[namespace])
            if check_health is not None and not states_by_namespace[namespace]:
                health = check_health(region, namespace, namespaces[namespace])
            services.append(
                {
                    "id": f"{connection_id}:{namespace}:{region}",
                    "connectionId": connection_id,
                    "provider": "aws",
                    "key": namespace,
                    "name": name,
                    "region": region,
                    "health": health,
                    "curated": curated,
                    "provenance": {"origin": "real", "fetchedAt": fetched_at},
                }
            )
    return services
