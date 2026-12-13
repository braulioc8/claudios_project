"""Curated AWS services and metrics catalog."""

from backend.catalog.loader import (
    VALID_STATS,
    build_metric_descriptor,
    get_curated_descriptors,
    get_service_display_name,
    is_curated_service,
    load_catalog,
    resolve_billing_service_key,
    sort_descriptors,
)

__all__ = [
    "VALID_STATS",
    "build_metric_descriptor",
    "get_curated_descriptors",
    "get_service_display_name",
    "is_curated_service",
    "load_catalog",
    "resolve_billing_service_key",
    "sort_descriptors",
]
