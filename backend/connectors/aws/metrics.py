"""Read AWS CloudWatch metrics and normalize them to the public contract.

The hosting API supplies authorized connections and temporary CloudWatch clients.
This module never receives or returns long-lived AWS credentials.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import importlib
import importlib.util
from typing import Any, Callable, Mapping


VALID_STATS = frozenset({"Sum", "Average", "Minimum", "Maximum", "SampleCount", "p50", "p90", "p95", "p99"})


def _catalog_or_none(catalog: Any) -> Any:
    if catalog is not None:
        return catalog
    if importlib.util.find_spec("backend.catalog") is None:
        return None
    return importlib.import_module("backend.catalog")


def _utc_iso(value: datetime) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware datetime required")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _connected(connection: Mapping[str, Any]) -> tuple[str, list[str]]:
    if connection.get("provider") != "aws" or connection.get("status") != "connected":
        raise ValueError("connected AWS connection required")
    connection_id, regions = connection.get("id"), connection.get("regions")
    if not isinstance(connection_id, str) or not connection_id or not isinstance(regions, list) or not regions:
        raise ValueError("connection id and regions required")
    if not all(isinstance(region, str) and region for region in regions):
        raise ValueError("invalid connection region")
    return connection_id, list(dict.fromkeys(regions))


def _list_metrics(client: Any, *, namespace: str | None = None):
    request = {"RecentlyActive": "PT3H"}
    seen_tokens: set[str] = set()
    if namespace:
        request["Namespace"] = namespace
    while True:
        try:
            response = client.list_metrics(**request)
        except Exception:
            raise RuntimeError("CloudWatch ListMetrics failed") from None
        yield from response.get("Metrics", [])
        token = response.get("NextToken")
        if not token:
            break
        if token in seen_tokens:
            raise RuntimeError("CloudWatch ListMetrics repeated a pagination token")
        seen_tokens.add(token)
        request["NextToken"] = token


def _descriptor(catalog: Any, connection_id: str, namespace: str, name: str,
                dimensions: dict[str, str], region: str, *, stat: str | None = None) -> dict[str, Any]:
    if catalog is not None:
        options = {"dimensions": dimensions, "region": region}
        if stat is not None:
            options["stat"] = stat
        return catalog.build_metric_descriptor(connection_id, namespace, name, **options)
    ref = {"connectionId": connection_id, "service": namespace, "metric": name,
           "stat": stat or "Average", "region": region}
    if dimensions:
        ref["dimensions"] = dimensions
    return {"ref": ref, "label": name, "unit": "None", "curated": False}


def list_service_metrics(connection: Mapping[str, Any], service_id: str, *,
                         client_factory: Callable[[Mapping[str, Any], str], Any],
                         catalog: Any = None) -> list[dict[str, Any]]:
    """List observed metrics for one discovered service; curated metrics come first."""
    connection_id, regions = _connected(connection)
    prefix = f"{connection_id}:"
    if not isinstance(service_id, str) or not service_id.startswith(prefix):
        raise ValueError("service does not belong to connection")
    remainder = service_id[len(prefix):]
    namespace, separator, region = remainder.rpartition(":")
    if not separator or not namespace.startswith("AWS/") or region not in regions:
        raise ValueError("invalid AWS service id or region")
    catalog = _catalog_or_none(catalog)
    observed: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, Any]] = {}
    for metric in _list_metrics(client_factory(connection, region), namespace=namespace):
        if (not isinstance(metric, dict) or metric.get("Namespace") != namespace
                or not isinstance(metric.get("MetricName"), str)):
            raise RuntimeError("CloudWatch ListMetrics returned an invalid metric")
        try:
            dimensions = {entry["Name"]: entry["Value"] for entry in metric.get("Dimensions", [])}
        except (KeyError, TypeError):
            raise RuntimeError("CloudWatch ListMetrics returned invalid dimensions") from None
        key = metric["MetricName"], tuple(sorted(dimensions.items()))
        observed[key] = _descriptor(catalog, connection_id, namespace, key[0], dimensions, region)
    descriptors = list(observed.values())
    if catalog is not None:
        return catalog.sort_descriptors(descriptors, namespace)
    return sorted(descriptors, key=lambda item: (not item["curated"], item["ref"]["metric"],
                                                  sorted(item["ref"].get("dimensions", {}).items())))


def _validate_ref(ref: Mapping[str, Any], connections: Mapping[str, Mapping[str, Any]]) -> tuple[Mapping[str, Any], str]:
    connection_id = ref.get("connectionId")
    connection = connections.get(connection_id)
    if connection is None:
        raise ValueError("unknown or unauthorized connection")
    actual_id, regions = _connected(connection)
    if actual_id != connection_id:
        raise ValueError("connection id mismatch")
    region = ref.get("region")
    if region is None:
        if len(regions) != 1:
            raise ValueError("region required for a multi-region connection")
        region = regions[0]
    if region not in regions:
        raise ValueError("region is not enabled for connection")
    if not isinstance(ref.get("service"), str) or not ref["service"].startswith("AWS/"):
        raise ValueError("invalid AWS service")
    if not isinstance(ref.get("metric"), str) or not ref["metric"] or ref.get("stat") not in VALID_STATS:
        raise ValueError("invalid metric or statistic")
    dimensions = ref.get("dimensions", {})
    if not isinstance(dimensions, dict) or len(dimensions) > 10 or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in dimensions.items()
    ):
        raise ValueError("invalid metric dimensions")
    return connection, region


def query(refs: list[dict[str, Any]], from_dt: datetime, to_dt: datetime,
          period_seconds: int = 300, *, connections: Mapping[str, Mapping[str, Any]],
          client_factory: Callable[[Mapping[str, Any], str], Any], catalog: Any = None,
          now: datetime | None = None) -> list[dict[str, Any]]:
    """Return one chronological Series per ref, including empty observed series."""
    if not isinstance(refs, list) or not 1 <= len(refs) <= 20:
        raise ValueError("query requires 1 to 20 metric refs")
    if not isinstance(period_seconds, int) or isinstance(period_seconds, bool) or period_seconds < 60:
        raise ValueError("periodSeconds must be at least 60")
    _utc_iso(from_dt)
    _utc_iso(to_dt)
    if from_dt >= to_dt:
        raise ValueError("from must precede to")
    fetched_at = _utc_iso(now or datetime.now(timezone.utc))
    catalog = _catalog_or_none(catalog)
    groups: dict[tuple[str, str], list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, ref in enumerate(refs):
        if not isinstance(ref, dict):
            raise ValueError("invalid metric ref")
        connection, region = _validate_ref(ref, connections)
        groups[connection["id"], region].append((index, ref))

    series: list[dict[str, Any] | None] = [None] * len(refs)
    for (connection_id, region), group in groups.items():
        connection = connections[connection_id]
        queries = []
        for index, ref in group:
            dimensions = ref.get("dimensions", {})
            queries.append({
                "Id": f"m{index}",
                "MetricStat": {"Metric": {"Namespace": ref["service"], "MetricName": ref["metric"],
                                          "Dimensions": [{"Name": key, "Value": value}
                                                         for key, value in sorted(dimensions.items())]},
                               "Period": period_seconds, "Stat": ref["stat"]},
                "ReturnData": True,
            })
        request = {"MetricDataQueries": queries, "StartTime": from_dt,
                   "EndTime": to_dt, "ScanBy": "TimestampAscending"}
        expected_ids = {item["Id"] for item in queries}
        results: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
        client = client_factory(connection, region)
        seen_tokens: set[str] = set()
        returned_ids: set[str] = set()
        partial_ids: set[str] = set()
        while True:
            try:
                response = client.get_metric_data(**request)
            except Exception:
                raise RuntimeError("CloudWatch GetMetricData failed") from None
            if response.get("Messages"):
                raise RuntimeError("CloudWatch metric query returned messages")
            for result in response.get("MetricDataResults", []):
                result_id = result.get("Id")
                if result_id not in expected_ids:
                    raise RuntimeError("unexpected CloudWatch metric result")
                if result.get("Messages"):
                    raise RuntimeError("CloudWatch metric result returned messages")
                returned_ids.add(result_id)
                status = result.get("StatusCode")
                if status not in ("Complete", "PartialData"):
                    raise RuntimeError("CloudWatch metric query did not complete")
                if status == "PartialData":
                    partial_ids.add(result_id)
                else:
                    partial_ids.discard(result_id)
                timestamps, values = result.get("Timestamps", []), result.get("Values", [])
                if len(timestamps) != len(values):
                    raise RuntimeError("CloudWatch returned mismatched data points")
                results[result_id].extend(zip(timestamps, values))
            token = response.get("NextToken")
            if not token:
                break
            if token in seen_tokens:
                raise RuntimeError("CloudWatch GetMetricData repeated a pagination token")
            seen_tokens.add(token)
            request["NextToken"] = token
        if returned_ids != expected_ids:
            raise RuntimeError("CloudWatch omitted a requested metric result")
        if partial_ids:
            raise RuntimeError("CloudWatch returned incomplete metric data")
        for index, ref in group:
            descriptor = _descriptor(catalog, connection_id, ref["service"], ref["metric"],
                                     ref.get("dimensions", {}), region, stat=ref["stat"])
            points = [{"t": _utc_iso(timestamp), "v": value}
                      for timestamp, value in sorted(results[f"m{index}"], key=lambda item: item[0])]
            series[index] = {"ref": dict(ref), "label": descriptor["label"], "unit": descriptor["unit"],
                             "periodSeconds": period_seconds, "points": points,
                             "provenance": {"origin": "real", "fetchedAt": fetched_at}}
    return series
