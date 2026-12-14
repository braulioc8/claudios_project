"""Read CloudWatch Logs from an already authorized AWS connection.

The API supplies a temporary Logs client for each configured region. It must
authorize the workspace before passing the connection or exposing the result.
"""

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Callable, Mapping

from backend.shared.redaction import redact_message


_MAX_GROUPS = 100
_MAX_PAGES_PER_QUERY = 10
_MAX_TOTAL_PAGES = 100
_MAX_EVENTS_SCANNED = 5000
_MAX_EVENT_BYTES = 2_000_000
_ERROR = re.compile(r"\b(?:error|fatal|exception|critical)\b", re.IGNORECASE)
_WARN = re.compile(r"\b(?:warn|warning)\b", re.IGNORECASE)


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware datetime required")
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _pages(client: Any, operation: str, request: dict[str, Any]):
    token = None
    seen = set()
    for _ in range(_MAX_PAGES_PER_QUERY):
        params = dict(request)
        if token:
            params["nextToken"] = token
        try:
            response = getattr(client, operation)(**params)
        except Exception:
            raise RuntimeError(f"CloudWatch Logs {operation} failed") from None
        if not isinstance(response, Mapping):
            raise RuntimeError(f"CloudWatch Logs {operation} returned an invalid page")
        yield response
        token = response.get("nextToken")
        if not token:
            return
        if not isinstance(token, str) or token in seen:
            raise RuntimeError(f"CloudWatch Logs {operation} repeated a pagination token")
        seen.add(token)
    raise RuntimeError(f"CloudWatch Logs {operation} exceeded the page limit")


def _service(group: str) -> str:
    if group.startswith("/aws/lambda/"):
        return "AWS/Lambda"
    if group.startswith("/aws/apigateway/") or group.startswith("API-Gateway-Execution-Logs_"):
        return "AWS/ApiGateway"
    return "AWS/CloudWatchLogs"


def _level(message: str) -> str:
    if _ERROR.search(message):
        return "error"
    if _WARN.search(message):
        return "warn"
    return "info"


def logs(connection: Mapping[str, Any], *, client_factory: Callable[[Mapping[str, Any], str], Any],
         service: str | None = None, level: str | None = None, limit: int = 50,
         now: datetime | None = None, lookback_minutes: int = 60) -> list[dict[str, Any]]:
    """Return recent redacted ``LogEntry`` objects, newest first.

    Calls only DescribeLogGroups and FilterLogEvents. Oversized scans and
    provider failures fail explicitly rather than returning incomplete data.
    """
    if connection.get("provider") != "aws" or connection.get("status") != "connected":
        raise ValueError("connected AWS connection required")
    connection_id, regions = connection.get("id"), connection.get("regions")
    if not isinstance(connection_id, str) or not connection_id or not isinstance(regions, list) or not regions:
        raise ValueError("connection id and regions required")
    if not all(isinstance(region, str) and region for region in regions):
        raise ValueError("invalid connection region")
    if service is not None and (not isinstance(service, str) or not service):
        raise ValueError("invalid service")
    if level is not None and level not in ("error", "warn", "info"):
        raise ValueError("invalid level")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    if isinstance(lookback_minutes, bool) or not isinstance(lookback_minutes, int) or not 1 <= lookback_minutes <= 1440:
        raise ValueError("lookback_minutes must be between 1 and 1440")

    fetched = _utc(now if now is not None else datetime.now(timezone.utc))
    start_ms = int((fetched - timedelta(minutes=lookback_minutes)).timestamp() * 1000)
    end_ms = int(fetched.timestamp() * 1000) + 1
    fetched_at = _iso(fetched)
    entries: list[tuple[int, dict[str, Any]]] = []
    groups_read = 0
    pages_read = 0
    events_scanned = 0
    event_bytes_scanned = 0
    for region in dict.fromkeys(regions):
        try:
            client = client_factory(connection, region)
        except Exception:
            raise RuntimeError("CloudWatch Logs client unavailable") from None
        for page in _pages(client, "describe_log_groups", {"limit": 50}):
            pages_read += 1
            if pages_read > _MAX_TOTAL_PAGES:
                raise RuntimeError("CloudWatch Logs total page limit exceeded")
            groups = page.get("logGroups")
            if not isinstance(groups, list):
                raise RuntimeError("CloudWatch Logs returned invalid log groups")
            for group in groups:
                if not isinstance(group, Mapping) or not isinstance(group.get("logGroupName"), str):
                    raise RuntimeError("CloudWatch Logs returned an invalid log group")
                name = group["logGroupName"]
                if service is not None and _service(name) != service:
                    continue
                groups_read += 1
                if groups_read > _MAX_GROUPS:
                    raise RuntimeError("CloudWatch Logs group limit exceeded")
                request = {"logGroupName": name, "startTime": start_ms,
                           "endTime": end_ms, "limit": min(100, max(50, limit)),
                           "startFromHead": False}
                seen_events = set()
                for event_page in _pages(client, "filter_log_events", request):
                    pages_read += 1
                    if pages_read > _MAX_TOTAL_PAGES:
                        raise RuntimeError("CloudWatch Logs total page limit exceeded")
                    events = event_page.get("events")
                    if not isinstance(events, list):
                        raise RuntimeError("CloudWatch Logs returned invalid events")
                    events_scanned += len(events)
                    if events_scanned > _MAX_EVENTS_SCANNED:
                        raise RuntimeError("CloudWatch Logs event scan limit exceeded")
                    for event in events:
                        if not isinstance(event, Mapping) or not isinstance(event.get("timestamp"), int) or isinstance(event.get("timestamp"), bool) or not isinstance(event.get("message"), str):
                            raise RuntimeError("CloudWatch Logs returned an invalid event")
                        event_bytes_scanned += len(event["message"].encode("utf-8"))
                        if event_bytes_scanned > _MAX_EVENT_BYTES:
                            raise RuntimeError("CloudWatch Logs event size limit exceeded")
                        if not start_ms <= event["timestamp"] < end_ms:
                            continue
                        event_id = event.get("eventId")
                        if event_id is not None:
                            if not isinstance(event_id, str):
                                raise RuntimeError("CloudWatch Logs returned an invalid event ID")
                            if event_id in seen_events:
                                continue
                            seen_events.add(event_id)
                        raw_message = event["message"]
                        event_level = _level(raw_message)
                        if level is not None and event_level != level:
                            continue
                        try:
                            event_time = datetime.fromtimestamp(event["timestamp"] / 1000, timezone.utc)
                        except (ValueError, OverflowError, OSError):
                            raise RuntimeError("CloudWatch Logs returned an invalid timestamp") from None
                        entries.append((event["timestamp"],
                                        {"connectionId": connection_id, "service": _service(name),
                                         "at": _iso(event_time), "level": event_level,
                                         "message": redact_message(raw_message),
                                         "provenance": {"origin": "real", "fetchedAt": fetched_at}}))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [entry for _, entry in entries[:limit]]
