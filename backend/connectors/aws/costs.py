"""Read AWS Cost Explorer costs per service with TTL cache normalized to contract/openapi.yaml."""

from __future__ import annotations

from collections import defaultdict
import copy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import importlib
import importlib.util
import json
from typing import Any, Callable, Mapping, Protocol

COST_EXPLORER_REGION = "us-east-1"
DEFAULT_CACHE_TTL_SECONDS = 21600  # 6 hours; Cost Explorer charges USD 0.01 per request.

_FALLBACK_BILLING_ALIASES = {
    "AWS Lambda": "AWS/Lambda",
    "Amazon API Gateway": "AWS/ApiGateway",
    "Amazon DynamoDB": "AWS/DynamoDB",
    "Amazon Simple Storage Service": "AWS/S3",
    "Amazon Elastic Compute Cloud - Compute": "AWS/EC2",
    "EC2 - Other": "AWS/EC2",
    "Amazon Relational Database Service": "AWS/RDS",
    "Amazon Simple Queue Service": "AWS/SQS",
    "Amazon Simple Notification Service": "AWS/SNS",
    "Amazon CloudFront": "AWS/CloudFront",
    "Amazon Bedrock": "AWS/Bedrock",
}


class CostCache(Protocol):
    """Injectable TTL cache for normalized CostItem lists."""

    def get(self, cache_key: str, *, now_epoch: int) -> list[dict[str, Any]] | None:
        """Return unexpired cached items or None on miss/expiry."""
        ...

    def set(self, cache_key: str, items: list[dict[str, Any]], *, ttl_epoch: int) -> None:
        """Persist items until ttl_epoch (Unix seconds)."""
        ...


class InMemoryCostCache:
    """Ephemeral in-memory TTL cache for local runs and unit tests."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[int, list[dict[str, Any]]]] = {}

    def get(self, cache_key: str, *, now_epoch: int) -> list[dict[str, Any]] | None:
        entry = self._entries.get(cache_key)
        if entry is None:
            return None
        ttl_epoch, items = entry
        if ttl_epoch <= now_epoch:
            self._entries.pop(cache_key, None)
            return None
        return copy.deepcopy(items)

    def set(self, cache_key: str, items: list[dict[str, Any]], *, ttl_epoch: int) -> None:
        self._entries[cache_key] = (ttl_epoch, copy.deepcopy(items))


class DynamoDBCostCache:
    """DynamoDB-backed TTL cache for AWS Cost Explorer responses."""

    def __init__(
        self,
        client: Any,
        table_name: str,
        *,
        pk_attr: str = "pk",
        payload_attr: str = "payload",
        ttl_attr: str = "ttl",
    ) -> None:
        if not table_name:
            raise ValueError("DynamoDB table_name is required")
        self._client = client
        self._table_name = table_name
        self._pk_attr = pk_attr
        self._payload_attr = payload_attr
        self._ttl_attr = ttl_attr

    def get(self, cache_key: str, *, now_epoch: int) -> list[dict[str, Any]] | None:
        try:
            response = self._client.get_item(
                TableName=self._table_name,
                Key={self._pk_attr: {"S": cache_key}},
            )
        except Exception:
            raise RuntimeError("DynamoDB cost cache read failed") from None

        item = response.get("Item")
        if not isinstance(item, Mapping):
            return None

        ttl_attr = item.get(self._ttl_attr, {})
        payload_attr = item.get(self._payload_attr, {})
        try:
            ttl_epoch = int(ttl_attr["N"])
            raw_payload = payload_attr["S"]
        except (KeyError, TypeError, ValueError):
            return None

        # Enforce TTL in code because DynamoDB background deletion can lag.
        if ttl_epoch <= now_epoch:
            return None

        try:
            parsed = json.loads(raw_payload)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, list) else None

    def set(self, cache_key: str, items: list[dict[str, Any]], *, ttl_epoch: int) -> None:
        try:
            self._client.put_item(
                TableName=self._table_name,
                Item={
                    self._pk_attr: {"S": cache_key},
                    self._payload_attr: {"S": json.dumps(items, separators=(",", ":"))},
                    self._ttl_attr: {"N": str(ttl_epoch)},
                },
            )
        except Exception:
            raise RuntimeError("DynamoDB cost cache write failed") from None


def _catalog_or_none(catalog: Any | None) -> Any | None:
    if catalog is not None:
        return catalog
    if importlib.util.find_spec("backend.catalog") is None:
        return None
    return importlib.import_module("backend.catalog")


def _resolve_service_key(billing_name: str, catalog: Any | None) -> str:
    if catalog is not None and hasattr(catalog, "resolve_billing_service_key"):
        return str(catalog.resolve_billing_service_key(billing_name))
    return _FALLBACK_BILLING_ALIASES.get(billing_name, billing_name)


def _parse_date(value: date | str, field_name: str) -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a date or YYYY-MM-DD string, not datetime")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError(f"{field_name} must be a valid YYYY-MM-DD date")


def _utc_moment(now: datetime | None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(timezone.utc)


def _validate_connection(connection: Mapping[str, Any]) -> str:
    if connection.get("provider") != "aws" or connection.get("status") != "connected":
        raise ValueError("connection must be a connected AWS connection")
    connection_id = connection.get("id")
    if not isinstance(connection_id, str) or not connection_id:
        raise ValueError("connection.id is required")
    return connection_id


def _build_cache_key(workspace: str | None, connection_id: str, from_iso: str, to_iso: str) -> str:
    if workspace:
        return f"costs#{workspace}#{connection_id}#{from_iso}#{to_iso}"
    return f"costs#{connection_id}#{from_iso}#{to_iso}"


def _fetch_cost_pages(client: Any, start_iso: str, end_exclusive_iso: str) -> list[dict[str, Any]]:
    request: dict[str, Any] = {
        "TimePeriod": {"Start": start_iso, "End": end_exclusive_iso},
        "Granularity": "MONTHLY",
        "Metrics": ["UnblendedCost"],
        "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }
    pages: list[dict[str, Any]] = []
    seen_tokens: set[str] = set()
    while True:
        try:
            response = client.get_cost_and_usage(**request)
        except Exception:
            raise RuntimeError("AWS Cost Explorer GetCostAndUsage failed") from None
        pages.append(response)
        token = response.get("NextPageToken")
        if not token:
            return pages
        if token in seen_tokens:
            raise RuntimeError("AWS Cost Explorer GetCostAndUsage repeated a pagination token")
        seen_tokens.add(token)
        request["NextPageToken"] = token


def _aggregate_amounts(pages: list[dict[str, Any]], catalog: Any | None) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for page in pages:
        for period in page.get("ResultsByTime", []):
            for group in period.get("Groups", []):
                keys = group.get("Keys") or []
                if not keys or not isinstance(keys[0], str):
                    raise RuntimeError("AWS Cost Explorer returned a group without service key")
                metric = group.get("Metrics", {}).get("UnblendedCost")
                if not isinstance(metric, Mapping) or "Amount" not in metric:
                    raise RuntimeError("AWS Cost Explorer returned missing UnblendedCost metric")
                unit = metric.get("Unit")
                if unit is not None and unit != "USD":
                    raise RuntimeError(f"Unsupported Cost Explorer currency unit '{unit}'")
                try:
                    amount = Decimal(str(metric["Amount"]))
                except (InvalidOperation, ValueError):
                    raise RuntimeError("AWS Cost Explorer returned an invalid cost amount") from None
                service_key = _resolve_service_key(keys[0], catalog)
                totals[service_key] += amount
    return totals


def costs(
    connection: Mapping[str, Any],
    from_date: date | str,
    to_date: date | str,
    *,
    client_factory: Callable[[Mapping[str, Any], str], Any],
    cache: CostCache | None = None,
    catalog: Any | None = None,
    workspace: str | None = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    include_zero: bool = False,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return CostItem[] per AWS service for [from_date, to_date], cached with TTL."""
    connection_id = _validate_connection(connection)
    from_d = _parse_date(from_date, "from_date")
    to_d = _parse_date(to_date, "to_date")
    if from_d > to_d:
        raise ValueError("from_date must not exceed to_date")
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or ttl_seconds < 60:
        raise ValueError("ttl_seconds must be an integer >= 60")

    moment = _utc_moment(now)
    now_epoch = int(moment.timestamp())
    fetched_at = moment.isoformat().replace("+00:00", "Z")
    from_iso = from_d.isoformat()
    to_iso = to_d.isoformat()

    cache_key = _build_cache_key(workspace, connection_id, from_iso, to_iso)
    if cache is not None:
        cached = cache.get(cache_key, now_epoch=now_epoch)
        if cached is not None:
            return copy.deepcopy(cached)

    resolved_catalog = _catalog_or_none(catalog)
    client = client_factory(connection, COST_EXPLORER_REGION)
    # Cost Explorer TimePeriod.End is exclusive; add 1 day to include to_date.
    end_exclusive_iso = (to_d + timedelta(days=1)).isoformat()
    pages = _fetch_cost_pages(client, from_iso, end_exclusive_iso)
    totals = _aggregate_amounts(pages, resolved_catalog)

    items: list[dict[str, Any]] = []
    for service_key, amount in totals.items():
        rounded = round(float(amount), 6)
        if not include_zero and rounded == 0.0:
            continue
        items.append({
            "connectionId": connection_id,
            "provider": "aws",
            "service": service_key,
            "amountUsd": rounded,
            "periodStart": from_iso,
            "periodEnd": to_iso,
            "provenance": {"origin": "real", "fetchedAt": fetched_at},
        })

    items.sort(key=lambda item: (-item["amountUsd"], item["service"]))
    if cache is not None:
        cache.set(cache_key, items, ttl_epoch=now_epoch + ttl_seconds)
    return copy.deepcopy(items)
