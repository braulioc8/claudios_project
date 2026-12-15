"""Health of AWS services that have no CloudWatch alarm: the catalog's suggested thresholds, checked on recent data."""

from __future__ import annotations

from datetime import datetime, timedelta
import operator
from typing import Any, Callable, Iterable, Mapping

from . import metrics

WINDOW = timedelta(minutes=15)
MAX_REFS = 20   # per service and region: GetMetricData charges for each metric asked
_OPS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}

Observed = Iterable[tuple[str, tuple[tuple[str, str], ...]]]


def check(connection: Mapping[str, Any], region: str, service: str, observed: Observed, *,
          client_factory: Callable[[Mapping[str, Any], str], Any], catalog: Any, now: datetime) -> str:
    """`warning` when a suggested threshold is crossed, `ok` when none is, `unknown` when that cannot be told.

    Never `alarm`: the person did not choose these thresholds. `observed` are the metrics the service published in
    the last hours. One that is missing is not a problem: AWS publishes most error metrics only when they happen.
    """
    alerts = {d["ref"]["metric"]: d for d in catalog.get_curated_descriptors(connection["id"], service)
              if "suggestedAlert" in d}
    if not alerts:
        return "unknown"
    found: dict[str, list[tuple[tuple[str, str], ...]]] = {}
    for name, dimensions in observed:
        if name in alerts:
            found.setdefault(name, []).append(dimensions)
    refs = []
    for name, groups in sorted(found.items()):
        # Without dimensions it is the total of the service in the region, so its parts are not needed.
        for dimensions in [()] if () in groups else sorted(groups):
            refs.append({"connectionId": connection["id"], "service": service, "metric": name,
                         "stat": alerts[name]["ref"]["stat"], "region": region, "dimensions": dict(dimensions)})
    if not refs:
        return "ok"
    start = now - WINDOW
    start -= timedelta(minutes=start.minute % 5, seconds=start.second, microseconds=start.microsecond)
    for series in metrics.query(refs[:MAX_REFS], start, now, 300, connections={connection["id"]: connection},
                                client_factory=client_factory, catalog=catalog, now=now):
        alert = alerts[series["ref"]["metric"]]["suggestedAlert"]
        if any(_OPS[alert["op"]](point["v"], alert["value"]) for point in series["points"]):
            return "warning"
    return "ok" if len(refs) <= MAX_REFS else "unknown"   # some were not read
