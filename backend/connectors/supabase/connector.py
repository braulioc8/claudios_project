"""Supabase connector via Management API (read-only OAuth, Prometheus metrics, logs, estimated costs)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import importlib
import json
import math
import re
from typing import Any, Callable, Mapping, Sequence

from backend.connectors.supabase.auth import HttpClient, SUPABASE_PROJECTS_URL

SUPABASE_MANAGEMENT_BASE = "https://api.supabase.com/v1"

_PROM_SAMPLE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([^\s]+)(?:\s+([^\s]+))?$"
)
_PROM_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:\\.|[^"\\])*)"')

# Fallback secret redactor used when backend.shared.redaction is not yet merged on the milestone branch.
_FALLBACK_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]* )?PRIVATE KEY-----.*?-----END (?:[A-Z0-9 ]* )?PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_FALLBACK_FIELD = (
    r"(?:password|passwd|pwd|token|access[_-]?token|refresh[_-]?token|"
    r"session[_-]?token|api[_-]?key|apikey|secret|client[_-]?secret|"
    r"(?:aws[_-]?)?secret[_-]?access[_-]?key|(?:aws[_-]?)?access[_-]?key[_-]?id|"
    r"private[_-]?key|authorization|x-api-key|x-amz-security-token)"
)
_FALLBACK_QUOTED = re.compile(
    rf"(?i)(?P<key>[\"']?\b{_FALLBACK_FIELD}\b[\"']?\s*[=:]\s*)(?P<quote>[\"'])(?P<value>(?:\\.|[^\\])*?)(?P=quote)"
)
_FALLBACK_UNQUOTED = re.compile(
    rf"(?i)(?P<key>[\"']?\b{_FALLBACK_FIELD}\b[\"']?\s*[=:]\s*)(?P<value>[^\s\"'&,;}}>)\]]+)"
)
_FALLBACK_BEARER = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_FALLBACK_KNOWN = re.compile(
    r"\b(?:(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9_]{20,}|"
    r"sb_(?:secret|publishable)_[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{35}|"
    r"sk-[A-Za-z0-9_-]{20,})\b"
)
_FALLBACK_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_FALLBACK_EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")

_CURATED_METRICS: dict[str, list[dict[str, Any]]] = {
    "supabase/database": [
        {
            "metric": "pg_stat_database_numbackends",
            "stat": "Average",
            "label": "Conexiones activas",
            "unit": "Count",
            "description": "Sesiones conectadas actualmente a Postgres.",
            "suggestedAlert": {"op": "gt", "value": 80, "windowMinutes": 5},
        },
        {
            "metric": "pg_stat_database_xact_commit",
            "stat": "Sum",
            "label": "Transacciones confirmadas",
            "unit": "Count",
            "description": "Total acumulado de commits en la base de datos.",
        },
        {
            "metric": "pg_stat_database_xact_rollback",
            "stat": "Sum",
            "label": "Transacciones revertidas",
            "unit": "Count",
            "description": "Total de rollbacks registrados en Postgres.",
            "suggestedAlert": {"op": "gt", "value": 10, "windowMinutes": 5},
        },
        {
            "metric": "pg_database_size_bytes",
            "stat": "Average",
            "label": "Tamaño de la base de datos",
            "unit": "Bytes",
            "description": "Espacio en disco ocupado por la base de datos.",
        },
    ],
    "supabase/api": [
        {
            "metric": "rest_requests_total",
            "stat": "Sum",
            "label": "Peticiones API",
            "unit": "Count",
            "description": "Solicitudes procesadas por la API de Supabase.",
        },
        {
            "metric": "rest_errors_total",
            "stat": "Sum",
            "label": "Errores API (4xx/5xx)",
            "unit": "Count",
            "description": "Respuestas de error en la API de Supabase.",
            "suggestedAlert": {"op": "gt", "value": 10, "windowMinutes": 5},
        },
    ],
}

_ERROR_LOG_RE = re.compile(r"\b(?:error|fatal|exception|critical|5\d{2})\b", re.IGNORECASE)
_WARN_LOG_RE = re.compile(r"\b(?:warn|warning|429|timeout|4\d{2})\b", re.IGNORECASE)

_FIXED_LOGS_SQL_DATABASE = (
    "select timestamp, event_message, id, source, severity_text "
    "from logs where source = 'postgres_logs' "
    "order by timestamp desc limit 500"
)
_FIXED_LOGS_SQL_API = (
    "select timestamp, event_message, id, source, severity_text "
    "from logs where source = 'edge_logs' "
    "order by timestamp desc limit 500"
)
_FIXED_LOGS_SQL_ALL = (
    "select timestamp, event_message, id, source, severity_text "
    "from logs where source in ('postgres_logs', 'edge_logs') "
    "order by timestamp desc limit 500"
)


class SupabaseApiError(RuntimeError):
    """Sanitized error from Supabase Management API."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _redact(message: str) -> str:
    try:
        mod = importlib.import_module("backend.shared.redaction")
        if hasattr(mod, "redact_message"):
            return str(mod.redact_message(message))
    except ImportError:
        pass
    result = _FALLBACK_PRIVATE_KEY.sub("[redacted]", message)
    result = _FALLBACK_BEARER.sub(lambda m: f"{m.group(1)} [redacted]", result)
    result = _FALLBACK_QUOTED.sub(
        lambda m: f"{m.group('key')}{m.group('quote')}[redacted]{m.group('quote')}",
        result,
    )
    result = _FALLBACK_UNQUOTED.sub(lambda m: f"{m.group('key')}[redacted]", result)
    result = _FALLBACK_KNOWN.sub("[redacted]", result)
    result = _FALLBACK_JWT.sub("[redacted]", result)
    return _FALLBACK_EMAIL.sub("[redacted]", result)


def _utc_moment(now: datetime | None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _validate_connection(connection: Mapping[str, Any]) -> tuple[str, str]:
    if connection.get("provider") != "supabase" or connection.get("status") != "connected":
        raise ValueError("connection must be a connected Supabase connection")
    conn_id = connection.get("id")
    project_ref = connection.get("externalAccountId")
    if not isinstance(conn_id, str) or not conn_id:
        raise ValueError("connection.id is required")
    if not isinstance(project_ref, str) or not project_ref:
        raise ValueError("connection.externalAccountId (Supabase project ref) is required")
    return conn_id, project_ref


def _validate_project_grant(
    project_ref: str,
    allowed_project_refs: Sequence[str] | None,
) -> None:
    if allowed_project_refs is not None and project_ref not in allowed_project_refs:
        raise SupabaseApiError(
            "project_not_granted",
            "Supabase project is outside granted OAuth project_refs",
        )


def _map_project_health(status: Any) -> str:
    if not isinstance(status, str):
        return "unknown"
    upper = status.upper()
    if upper in ("ACTIVE_HEALTHY", "ACTIVE"):
        return "ok"
    if upper in ("COMING_UP", "GOING_DOWN", "RESTORING", "PAUSING", "UPGRADING"):
        return "warning"
    if upper in ("INACTIVE", "INIT_FAILED", "PAUSED", "REMOVED"):
        return "alarm"
    return "unknown"


def _api_get(
    http_client: HttpClient,
    url: str,
    access_token: str,
    *,
    params: Mapping[str, str] | None = None,
) -> tuple[int, str]:
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("access_token is required")
    try:
        status, body = http_client.request(
            "GET",
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            params=params,
        )
    except Exception:
        raise SupabaseApiError("unavailable", "Supabase Management API request failed") from None

    if status == 401:
        raise SupabaseApiError("unauthorized", "Supabase OAuth token expired or invalid")
    if status in (402, 403):
        raise SupabaseApiError(
            "plan_or_scope_restricted",
            "Supabase endpoint requires plan upgrade or missing analytics:read scope",
        )
    if status == 429:
        raise SupabaseApiError("rate_limited", "Supabase Management API rate limit exceeded")
    if status != 200:
        raise SupabaseApiError("unavailable", f"Supabase Management API returned HTTP {status}")
    return status, body


def parse_prometheus_text(text: str) -> list[dict[str, Any]]:
    """Parse Prometheus exposition text into normalized sample dicts."""
    if not isinstance(text, str):
        raise ValueError("Prometheus payload must be text")
    samples: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _PROM_SAMPLE_RE.match(line)
        if not match:
            continue
        metric_name, raw_labels, raw_value, _raw_ts = match.groups()
        try:
            value = float(raw_value)
        except ValueError:
            continue
        if not math.isfinite(value):
            continue
        labels: dict[str, str] = {}
        if raw_labels:
            for k, v in _PROM_LABEL_RE.findall(raw_labels):
                labels[k] = v.replace('\\"', '"').replace("\\\\", "\\")
        samples.append({"metric": metric_name, "labels": labels, "value": value})
    if not samples:
        raise SupabaseApiError(
            "malformed_payload",
            "Supabase Prometheus response contained no valid metric samples",
        )
    return samples


def _service_for_prometheus_metric(metric_name: str) -> str:
    for svc_key, entries in _CURATED_METRICS.items():
        if any(e["metric"] == metric_name for e in entries):
            return svc_key
    if metric_name.startswith(("pg_", "pgbouncer_", "postgres_")):
        return "supabase/database"
    return "supabase/api"


def _build_descriptor(
    connection_id: str,
    service_key: str,
    metric_name: str,
    dimensions: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    curated = next(
        (e for e in _CURATED_METRICS.get(service_key, []) if e["metric"] == metric_name),
        None,
    )
    ref: dict[str, Any] = {
        "connectionId": connection_id,
        "service": service_key,
        "metric": metric_name,
        "stat": curated["stat"] if curated else "Average",
    }
    if dimensions:
        ref["dimensions"] = dict(dimensions)
    if curated is None:
        return {"ref": ref, "label": metric_name, "unit": "Count", "curated": False}
    descriptor: dict[str, Any] = {
        "ref": ref,
        "label": curated["label"],
        "unit": curated["unit"],
        "curated": True,
        "description": curated["description"],
    }
    if "suggestedAlert" in curated:
        descriptor["suggestedAlert"] = dict(curated["suggestedAlert"])
    return descriptor


def discover(
    connection: Mapping[str, Any],
    *,
    access_token: str,
    http_client: HttpClient,
    allowed_project_refs: Sequence[str] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Discover active Supabase services for a connected project."""
    conn_id, project_ref = _validate_connection(connection)
    _validate_project_grant(project_ref, allowed_project_refs)
    fetched_at = _iso(_utc_moment(now))
    _, body = _api_get(http_client, SUPABASE_PROJECTS_URL, access_token)
    try:
        projects = json.loads(body)
    except json.JSONDecodeError:
        raise SupabaseApiError("unavailable", "Supabase projects response was not valid JSON") from None
    if not isinstance(projects, list):
        raise SupabaseApiError("unavailable", "Supabase projects response must be a list")

    matched = next(
        (p for p in projects if isinstance(p, Mapping) and (p.get("id") or p.get("ref")) == project_ref),
        None,
    )
    if matched is None:
        raise SupabaseApiError("plan_or_scope_restricted", "Supabase project not found in granted OAuth scope")

    health = _map_project_health(matched.get("status"))
    region = matched.get("region") if isinstance(matched.get("region"), str) else None

    services: list[dict[str, Any]] = []
    for svc_key, display_name in (
        ("supabase/database", "Base de datos (Postgres)"),
        ("supabase/api", "API REST"),
    ):
        svc: dict[str, Any] = {
            "id": f"{conn_id}:{svc_key}",
            "connectionId": conn_id,
            "provider": "supabase",
            "key": svc_key,
            "name": display_name,
            "resourceCount": 1,
            "health": health,
            "curated": True,
            "provenance": {"origin": "real", "fetchedAt": fetched_at},
        }
        if region:
            svc["region"] = region
        services.append(svc)
    return services


def list_service_metrics(
    connection: Mapping[str, Any],
    service_id: str,
    *,
    access_token: str,
    http_client: HttpClient,
    allowed_project_refs: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Scrape Supabase Prometheus endpoint and return curated + generic MetricDescriptors."""
    conn_id, project_ref = _validate_connection(connection)
    prefix = f"{conn_id}:"
    if not isinstance(service_id, str) or not service_id.startswith(prefix):
        raise ValueError("service_id does not belong to connection")
    service_key = service_id[len(prefix):]
    if service_key not in ("supabase/database", "supabase/api"):
        raise ValueError("invalid Supabase service_id")
    _validate_project_grant(project_ref, allowed_project_refs)

    url = f"{SUPABASE_MANAGEMENT_BASE}/projects/{project_ref}/analytics/endpoints/metrics"
    _, body = _api_get(http_client, url, access_token)
    samples = parse_prometheus_text(body)

    order_idx = {
        entry["metric"]: idx
        for idx, entry in enumerate(_CURATED_METRICS.get(service_key, []))
    }
    observed: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, Any]] = {}
    for sample in samples:
        metric_name = sample["metric"]
        if _service_for_prometheus_metric(metric_name) != service_key:
            continue
        dims = sample["labels"]
        key = (metric_name, tuple(sorted(dims.items())))
        observed[key] = _build_descriptor(conn_id, service_key, metric_name, dims)

    return sorted(
        observed.values(),
        key=lambda d: (
            0 if d["curated"] else 1,
            order_idx.get(d["ref"]["metric"], len(order_idx)) if d["curated"] else 0,
            d["ref"]["metric"],
            sorted(d["ref"].get("dimensions", {}).items()),
        ),
    )


def query(
    refs: list[Mapping[str, Any]],
    from_dt: datetime,
    to_dt: datetime,
    *,
    connections: Mapping[str, Mapping[str, Any]],
    token_provider: Callable[[Mapping[str, Any]], str],
    http_client: HttpClient,
    allowed_project_refs_by_connection: Mapping[str, Sequence[str] | None] | None = None,
    period_seconds: int = 300,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Query Supabase Prometheus metrics (single snapshot per project) normalized to Series[].

    Supabase's Prometheus endpoint returns a point-in-time scrape with no from/to range,
    so each series emits a single current sample timestamped with fetchedAt when
    fetchedAt falls within [from_dt, to_dt]. Out-of-range windows return empty points
    without emitting out-of-range samples or making unnecessary scrapes. Scrapes each
    project at most once per call to respect the 10 req/min limit.
    """
    if not isinstance(refs, list) or not 1 <= len(refs) <= 20:
        raise ValueError("query requires 1 to 20 metric refs")
    if isinstance(period_seconds, bool) or not isinstance(period_seconds, int) or period_seconds < 60:
        raise ValueError("periodSeconds must be >= 60")
    from_utc = _utc_moment(from_dt)
    to_utc = _utc_moment(to_dt)
    if from_utc >= to_utc:
        raise ValueError("from_dt must precede to_dt")

    moment = _utc_moment(now)
    fetched_at = _iso(moment)
    point_ts = fetched_at
    in_range = from_utc <= moment <= to_utc

    # Scrape each project at most once per query() call to respect Supabase's 10 req/min limit.
    scrapes: dict[str, list[dict[str, Any]]] = {}
    for ref in refs:
        if not isinstance(ref, Mapping):
            raise ValueError("invalid metric ref")
        conn_id = ref.get("connectionId")
        if not isinstance(conn_id, str) or conn_id not in connections:
            raise ValueError("unknown connectionId in MetricRef")
        if conn_id not in scrapes:
            connection = connections[conn_id]
            _, project_ref = _validate_connection(connection)
            if (
                allowed_project_refs_by_connection is not None
                and conn_id in allowed_project_refs_by_connection
            ):
                _validate_project_grant(
                    project_ref,
                    allowed_project_refs_by_connection[conn_id],
                )
            if in_range:
                token = token_provider(connection)
                url = f"{SUPABASE_MANAGEMENT_BASE}/projects/{project_ref}/analytics/endpoints/metrics"
                _, body = _api_get(http_client, url, token)
                scrapes[conn_id] = parse_prometheus_text(body)
            else:
                scrapes[conn_id] = []

    results: list[dict[str, Any]] = []
    for ref in refs:
        conn_id = ref["connectionId"]
        service_key = ref.get("service")
        metric_name = ref.get("metric")
        if not isinstance(service_key, str) or not isinstance(metric_name, str):
            raise ValueError("MetricRef requires service and metric")
        wanted_dims = dict(ref.get("dimensions") or {})
        samples = scrapes[conn_id]
        matched = [
            s["value"]
            for s in samples
            if s["metric"] == metric_name
            and all(s["labels"].get(k) == v for k, v in wanted_dims.items())
        ]
        descriptor = _build_descriptor(conn_id, service_key, metric_name, wanted_dims)
        points = [{"t": point_ts, "v": sum(matched)}] if (in_range and matched) else []
        results.append({
            "ref": dict(ref),
            "label": descriptor["label"],
            "unit": descriptor["unit"],
            "periodSeconds": period_seconds,
            "points": points,
            "provenance": {"origin": "real", "fetchedAt": fetched_at},
        })
    return results


def _log_service_from_source(source: Any) -> str:
    if isinstance(source, str) and "postgres" in source.lower():
        return "supabase/database"
    return "supabase/api"


def _log_level(row: Mapping[str, Any], message: str) -> str:
    explicit = row.get("severity_text") or row.get("level") or row.get("severity")
    if isinstance(explicit, str):
        low = explicit.strip().lower()
        if low in ("error", "err", "fatal", "critical", "panic", "alert", "emerg", "emergency"):
            return "error"
        if low in ("warn", "warning"):
            return "warn"
        if low in ("info", "information", "notice", "log", "debug"):
            return "info"
    status_code = row.get("status_code") or row.get("status")
    if isinstance(status_code, int) and not isinstance(status_code, bool):
        if status_code >= 500:
            return "error"
        if status_code >= 400:
            return "warn"
    if _ERROR_LOG_RE.search(message):
        return "error"
    if _WARN_LOG_RE.search(message):
        return "warn"
    return "info"


def _parse_log_timestamp(raw_ts: Any) -> tuple[int, str]:
    if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool):
        if not math.isfinite(raw_ts):
            raise SupabaseApiError("unavailable", "Supabase log entry had invalid timestamp")
        # Supabase logs often use microseconds or milliseconds since epoch.
        seconds = raw_ts / 1_000_000 if raw_ts > 10_000_000_000_000 else (
            raw_ts / 1_000 if raw_ts > 10_000_000_000 else raw_ts
        )
        try:
            dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            raise SupabaseApiError("unavailable", "Supabase log entry had invalid timestamp") from None
        return int(seconds * 1000), _iso(dt)
    if isinstance(raw_ts, str) and raw_ts:
        try:
            dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        except ValueError:
            raise SupabaseApiError("unavailable", "Supabase log entry had invalid timestamp") from None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_utc = dt.astimezone(timezone.utc)
        return int(dt_utc.timestamp() * 1000), _iso(dt_utc)
    raise SupabaseApiError("unavailable", "Supabase log entry missing valid timestamp")


def logs(
    connection: Mapping[str, Any],
    *,
    access_token: str,
    http_client: HttpClient,
    allowed_project_refs: Sequence[str] | None = None,
    service: str | None = None,
    level: str | None = None,
    limit: int = 50,
    now: datetime | None = None,
    lookback_minutes: int = 60,
) -> list[dict[str, Any]]:
    """Read recent redacted LogEntries from Supabase Management API (max 24h window)."""
    conn_id, project_ref = _validate_connection(connection)
    if service is not None and service not in ("supabase/database", "supabase/api"):
        raise ValueError("service must be supabase/database or supabase/api")
    if level is not None and level not in ("error", "warn", "info"):
        raise ValueError("level must be error, warn or info")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    if isinstance(lookback_minutes, bool) or not isinstance(lookback_minutes, int) or not 1 <= lookback_minutes <= 1440:
        raise ValueError("lookback_minutes must be between 1 and 1440 (24h Supabase limit)")
    _validate_project_grant(project_ref, allowed_project_refs)

    moment = _utc_moment(now)
    fetched_at = _iso(moment)
    start_iso = _iso(moment - timedelta(minutes=lookback_minutes))

    fixed_sql = (
        _FIXED_LOGS_SQL_DATABASE
        if service == "supabase/database"
        else (_FIXED_LOGS_SQL_API if service == "supabase/api" else _FIXED_LOGS_SQL_ALL)
    )
    url = f"{SUPABASE_MANAGEMENT_BASE}/projects/{project_ref}/analytics/endpoints/logs"
    _, body = _api_get(
        http_client,
        url,
        access_token,
        params={
            "iso_timestamp_start": start_iso,
            "iso_timestamp_end": fetched_at,
            "sql": fixed_sql,
        },
    )
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise SupabaseApiError("unavailable", "Supabase logs response was not valid JSON") from None
    if not isinstance(payload, Mapping) or payload.get("error"):
        raise SupabaseApiError("unavailable", "Supabase logs endpoint reported an error")

    if "result" not in payload or not isinstance(payload.get("result"), list):
        raise SupabaseApiError("malformed_payload", "Supabase logs response missing list 'result'")
    rows = payload["result"]

    entries: list[tuple[int, dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        raw_message = str(row.get("event_message") or row.get("message") or "")
        if not raw_message:
            continue
        row_service = _log_service_from_source(row.get("source") or row.get("metadata"))
        if service is not None and row_service != service:
            continue
        row_level = _log_level(row, raw_message)
        if level is not None and row_level != level:
            continue
        sort_ms, at_iso = _parse_log_timestamp(row.get("timestamp"))
        entries.append((
            sort_ms,
            {
                "connectionId": conn_id,
                "service": row_service,
                "at": at_iso,
                "level": row_level,
                "message": _redact(raw_message),
                "provenance": {"origin": "real", "fetchedAt": fetched_at},
            },
        ))

    entries.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in entries[:limit]]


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


def costs(
    connection: Mapping[str, Any],
    from_date: date | str,
    to_date: date | str,
    *,
    plan_monthly_usd: float | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return estimated CostItem[] when a verified plan rate is supplied, else [].

    Supabase's Management API does not expose a public billing breakdown endpoint, so
    costs() returns [] by default and emits an 'estimated' base-plan entry (excluding
    usage overages) only when plan_monthly_usd is explicitly configured.
    """
    conn_id, _ = _validate_connection(connection)
    from_d = _parse_date(from_date, "from_date")
    to_d = _parse_date(to_date, "to_date")
    if from_d > to_d:
        raise ValueError("from_date must not exceed to_date")
    if plan_monthly_usd is None:
        return []
    if (
        isinstance(plan_monthly_usd, bool)
        or not isinstance(plan_monthly_usd, (int, float))
        or not math.isfinite(plan_monthly_usd)
        or plan_monthly_usd < 0
    ):
        raise ValueError("plan_monthly_usd must be a finite non-negative number")

    fetched_at = _iso(_utc_moment(now))
    return [
        {
            "connectionId": conn_id,
            "provider": "supabase",
            "service": "supabase/plan",
            "amountUsd": round(float(plan_monthly_usd), 2),
            "periodStart": from_d.isoformat(),
            "periodEnd": to_d.isoformat(),
            "provenance": {"origin": "estimated", "fetchedAt": fetched_at},
        }
    ]
