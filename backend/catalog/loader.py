"""Curated AWS service and metric catalog normalized to contract/openapi.yaml."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("aws_services.json")

VALID_STATS = frozenset({
    "Sum",
    "Average",
    "Minimum",
    "Maximum",
    "SampleCount",
    "p50",
    "p90",
    "p95",
    "p99",
})


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    """Load the curated AWS catalog JSON from disk (cached)."""
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def is_curated_service(service_key: str) -> bool:
    """Return True if the given service key has curated metrics."""
    return service_key in load_catalog()["services"]


def get_service_display_name(service_key: str) -> str:
    """Return the human-friendly name for a service key."""
    services = load_catalog()["services"]
    if service_key in services:
        return services[service_key]["name"]
    if "/" in service_key:
        return service_key.split("/", 1)[1]
    return service_key


def resolve_billing_service_key(billing_name: str) -> str:
    """Map an AWS Cost Explorer billing service name to Service.key when known."""
    aliases = load_catalog().get("billingAliases", {})
    return aliases.get(billing_name, billing_name)


def _find_curated_metric(service_key: str, metric_name: str) -> dict[str, Any] | None:
    service = load_catalog()["services"].get(service_key)
    if not service:
        return None
    for entry in service["metrics"]:
        if entry["metric"] == metric_name:
            return entry
    return None


def build_metric_descriptor(
    connection_id: str,
    service_key: str,
    metric_name: str,
    *,
    dimensions: dict[str, str] | None = None,
    region: str | None = None,
    stat: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Build a MetricDescriptor dict matching contract/openapi.yaml."""
    curated_entry = _find_curated_metric(service_key, metric_name)
    effective_stat = stat or (curated_entry["stat"] if curated_entry else "Average")
    if effective_stat not in VALID_STATS:
        raise ValueError(f"Unsupported stat '{effective_stat}'; expected one of {sorted(VALID_STATS)}")

    ref: dict[str, Any] = {
        "connectionId": connection_id,
        "service": service_key,
        "metric": metric_name,
        "stat": effective_stat,
    }
    if dimensions:
        ref["dimensions"] = dict(dimensions)
    if region:
        ref["region"] = region

    if curated_entry is not None:
        descriptor: dict[str, Any] = {
            "ref": ref,
            "label": curated_entry["label"],
            "unit": curated_entry["unit"],
            "curated": True,
        }
        if "description" in curated_entry:
            descriptor["description"] = curated_entry["description"]
        if "suggestedAlert" in curated_entry and effective_stat == curated_entry["stat"]:
            descriptor["suggestedAlert"] = dict(curated_entry["suggestedAlert"])
        return descriptor

    return {
        "ref": ref,
        "label": metric_name,
        "unit": unit or "None",
        "curated": False,
    }


def get_curated_descriptors(
    connection_id: str,
    service_key: str,
    *,
    dimensions: dict[str, str] | None = None,
    region: str | None = None,
) -> list[dict[str, Any]]:
    """Return all curated MetricDescriptors for a service in catalog order."""
    service = load_catalog()["services"].get(service_key)
    if not service:
        return []
    return [
        build_metric_descriptor(
            connection_id,
            service_key,
            entry["metric"],
            dimensions=dimensions,
            region=region,
        )
        for entry in service["metrics"]
    ]


def sort_descriptors(
    descriptors: list[dict[str, Any]],
    service_key: str | None = None,
) -> list[dict[str, Any]]:
    """Order descriptors with curated metrics first (catalog order), then generic alphabetically."""
    order_index: dict[str, int] = {}
    if service_key and service_key in load_catalog()["services"]:
        order_index = {
            entry["metric"]: idx
            for idx, entry in enumerate(load_catalog()["services"][service_key]["metrics"])
        }

    def _sort_key(item: dict[str, Any]) -> tuple[int, int, str, tuple[tuple[str, str], ...]]:
        is_curated = bool(item.get("curated"))
        metric = item["ref"]["metric"]
        dims = tuple(sorted(item["ref"].get("dimensions", {}).items()))
        if is_curated:
            return (0, order_index.get(metric, len(order_index)), metric, dims)
        return (1, 0, metric, dims)

    return sorted(descriptors, key=_sort_key)
