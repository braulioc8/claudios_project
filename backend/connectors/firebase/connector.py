"""Firebase connector via Firebase Management API, Cloud Monitoring, and Cloud Logging."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib
import json
import math
import re
from typing import Any, Callable, Mapping, Sequence

from backend.connectors.firebase.auth import FIREBASE_PROJECTS_URL, HttpClient

CLOUD_MONITORING_BASE = "https://monitoring.googleapis.com/v3"
CLOUD_LOGGING_ENTRIES_URL = "https://logging.googleapis.com/v2/entries:list"

_SAFE_METRIC_RE = re.compile(r"^[a-zA-Z0-9_./-]+$")
_SAFE_LABEL_KEY_RE = re.compile(r"^[a-zA-Z0-9_.-]+$")
_ALLOWED_STATS = frozenset(
    {"Sum", "Average", "Minimum", "Maximum", "SampleCount", "p50", "p95", "p99"}   # Cloud Monitoring has no p90
)
_ALIGNER_BY_STAT: dict[str, str] = {
    "Sum": "ALIGN_SUM",
    "Average": "ALIGN_MEAN",
    "Minimum": "ALIGN_MIN",
    "Maximum": "ALIGN_MAX",
    "SampleCount": "ALIGN_COUNT",
    "p50": "ALIGN_PERCENTILE_50",
    "p95": "ALIGN_PERCENTILE_95",
    "p99": "ALIGN_PERCENTILE_99",
}

_SERVICE_META: dict[str, tuple[str, str]] = {
    "firebase/firestore": ("Cloud Firestore", "firestore.googleapis.com/"),
    "firebase/hosting": ("Firebase Hosting", "firebasehosting.googleapis.com/"),
    "firebase/auth": ("Firebase Auth", "identitytoolkit.googleapis.com/"),
    "firebase/functions": ("Cloud Functions", "cloudfunctions.googleapis.com/"),
}

_SERVICE_LOG_FILTERS: dict[str, str] = {
    "firebase/firestore": (
        '(protoPayload.serviceName="firestore.googleapis.com"'
        ' OR resource.type=("firestore.googleapis.com/Database" OR "datastore_database"))'
    ),
    "firebase/hosting": 'logName:"firebasehosting.googleapis.com"',
    "firebase/auth": 'logName:"identitytoolkit.googleapis.com"',
    "firebase/functions": 'resource.type=("cloud_function" OR "cloud_run_revision")',
}

_UNIT_MAP: dict[str, str] = {
    "1": "Count",
    "By": "Bytes",
    "ms": "Milliseconds",
    "s": "Seconds",
    "%": "Percent",
}
HISTORY = timedelta(days=42)   # Cloud Monitoring keeps at least six weeks of these metrics
# Units the dashboard does not show, converted to one it does.
_UNIT_SCALE: dict[str, tuple[str, float]] = {
    "ns": ("Milliseconds", 1e-6),
    "us": ("Milliseconds", 1e-3),
}

_CURATED_METRICS: dict[str, list[dict[str, Any]]] = {
    "firebase/firestore": [
        {
            "metric": "firestore.googleapis.com/document/read_count",
            "stat": "Sum",
            "label": "Lecturas de documentos",
            "unit": "Count",
            "description": "Cantidad de lecturas ejecutadas en Cloud Firestore.",
        },
        {
            "metric": "firestore.googleapis.com/document/write_count",
            "stat": "Sum",
            "label": "Escrituras de documentos",
            "unit": "Count",
            "description": "Cantidad de escrituras en Cloud Firestore.",
        },
        {
            "metric": "firestore.googleapis.com/document/delete_count",
            "stat": "Sum",
            "label": "Eliminaciones de documentos",
            "unit": "Count",
            "description": "Cantidad de eliminaciones en Cloud Firestore.",
        },
        {
            "metric": "firestore.googleapis.com/api/request_count",
            "stat": "Sum",
            "label": "Solicitudes a Firestore",
            "unit": "Count",
            "description": "Peticiones totales procesadas por la API de Firestore.",
            "suggestedAlert": {"op": "gt", "value": 5000, "windowMinutes": 5},
        },
    ],
    "firebase/hosting": [
        {
            "metric": "firebasehosting.googleapis.com/network/sent_bytes_count",
            "stat": "Sum",
            "label": "Bytes enviados (Hosting)",
            "unit": "Bytes",
            "description": "Tráfico saliente servido desde Firebase Hosting.",
        },
        {
            "metric": "firebasehosting.googleapis.com/storage/total_bytes",
            "stat": "Maximum",
            "label": "Espacio usado (Hosting)",
            "unit": "Bytes",
            "description": "Tamaño de los archivos guardados en Firebase Hosting.",
        },
    ],
    "firebase/auth": [
        {
            "metric": "identitytoolkit.googleapis.com/usage/daily_new_signin_count",
            "stat": "Sum",
            "label": "Usuarios activos nuevos del día",
            "unit": "Count",
            "description": "Usuarios que entraron por primera vez en el día con Firebase Auth.",
        },
        {
            "metric": "identitytoolkit.googleapis.com/usage/sent_sms_count",
            "stat": "Sum",
            "label": "SMS de verificación enviados",
            "unit": "Count",
            "description": "Códigos de verificación enviados por SMS con Firebase Auth.",
        },
    ],
    "firebase/functions": [
        {
            "metric": "cloudfunctions.googleapis.com/function/execution_count",
            "stat": "Sum",
            "label": "Ejecuciones de Cloud Functions",
            "unit": "Count",
            "description": "Invocaciones totales de funciones de Firebase.",
            "suggestedAlert": {"op": "gt", "value": 1000, "windowMinutes": 5},
        },
        {
            "metric": "cloudfunctions.googleapis.com/function/execution_times",
            "stat": "p95",
            "label": "Duración p95 de funciones",
            "unit": "Milliseconds",
            "sourceUnit": "ns",
            "description": "Latencia en el percentil 95 de Cloud Functions.",
            "suggestedAlert": {"op": "gt", "value": 2000, "windowMinutes": 5},
        },
    ],
}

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
    r"ya29\.[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9_-]{20,})\b"
)
_FALLBACK_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_FALLBACK_EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")


class FirebaseApiError(RuntimeError):
    """Sanitized error from Firebase / Google Cloud observability APIs."""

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


def _parse_iso(raw_ts: Any) -> datetime:
    if not isinstance(raw_ts, str) or not raw_ts:
        raise FirebaseApiError("malformed_payload", "Google timestamp field missing or empty")
    try:
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    except ValueError:
        raise FirebaseApiError("malformed_payload", "Google timestamp field had invalid ISO format") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_connection(connection: Mapping[str, Any]) -> tuple[str, str]:
    if connection.get("provider") != "firebase" or connection.get("status") != "connected":
        raise ValueError("connection must be a connected Firebase connection")
    conn_id = connection.get("id")
    project_id = connection.get("externalAccountId")
    if not isinstance(conn_id, str) or not conn_id:
        raise ValueError("connection.id is required")
    if not isinstance(project_id, str) or not project_id:
        raise ValueError("connection.externalAccountId (Google projectId) is required")
    return conn_id, project_id


def _api_request(
    http_client: HttpClient,
    method: str,
    url: str,
    access_token: str,
    *,
    params: Mapping[str, str] | None = None,
    json_body: Mapping[str, Any] | None = None,
) -> Mapping[str, Any]:
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("access_token is required")
    headers = {"Authorization": f"Bearer {access_token}"}
    if json_body is not None:
        headers["Content-Type"] = "application/json"

    try:
        status, body = http_client.request(
            method,
            url,
            headers=headers,
            params=params,
            json_body=json_body,
        )
    except Exception:
        raise FirebaseApiError("unavailable", "Google/Firebase API request failed") from None

    if status == 401:
        raise FirebaseApiError("token_expired", "Google OAuth access token expired or invalid")
    if status == 403:
        raise FirebaseApiError(
            "forbidden",
            "Missing OAuth scope or IAM read role on Firebase project",
        )
    if status == 429:
        raise FirebaseApiError("rate_limited", "Google Cloud API rate limit exceeded")
    if status != 200:
        raise FirebaseApiError("unavailable", f"Google/Firebase API returned HTTP {status}")

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        raise FirebaseApiError("malformed_payload", "Google/Firebase API response was not valid JSON") from None
    if not isinstance(parsed, Mapping):
        raise FirebaseApiError("malformed_payload", "Google/Firebase API JSON payload must be an object")
    return parsed


def _map_project_health(state: Any) -> str:
    if not isinstance(state, str):
        return "unknown"
    upper = state.upper()
    if upper == "ACTIVE":
        return "ok"
    if upper == "DELETED":
        return "alarm"
    return "unknown"


def _convert_unit(raw_unit: Any) -> tuple[str, float]:
    """The unit the dashboard shows for a Cloud Monitoring unit, and what to multiply its values by."""
    if not isinstance(raw_unit, str):
        return "Count", 1.0
    return _UNIT_SCALE.get(raw_unit, (_UNIT_MAP.get(raw_unit, "Count"), 1.0))


def _curated(service_key: str, metric_type: str) -> dict[str, Any] | None:
    return next((e for e in _CURATED_METRICS.get(service_key, []) if e["metric"] == metric_type), None)


def _build_descriptor(
    connection_id: str,
    service_key: str,
    metric_type: str,
    raw_descriptor: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    curated = _curated(service_key, metric_type)
    if curated is not None:
        descriptor: dict[str, Any] = {
            "ref": {
                "connectionId": connection_id,
                "service": service_key,
                "metric": metric_type,
                "stat": curated["stat"],
            },
            "label": curated["label"],
            "unit": curated["unit"],
            "curated": True,
            "description": curated["description"],
        }
        if "suggestedAlert" in curated:
            descriptor["suggestedAlert"] = dict(curated["suggestedAlert"])
        return descriptor

    raw = raw_descriptor or {}
    metric_kind = str(raw.get("metricKind") or "").upper()
    if raw.get("valueType") == "DISTRIBUTION":
        default_stat = "p95"   # a sum or a mean of a distribution is not a number in Cloud Monitoring
    else:
        default_stat = "Sum" if metric_kind in ("DELTA", "CUMULATIVE") else "Average"
    unit, _ = _convert_unit(raw.get("unit"))
    display = raw.get("displayName")
    label = display if isinstance(display, str) and display else metric_type.rsplit("/", 1)[-1]
    out: dict[str, Any] = {
        "ref": {
            "connectionId": connection_id,
            "service": service_key,
            "metric": metric_type,
            "stat": default_stat,
        },
        "label": label,
        "unit": unit,
        "curated": False,
    }
    desc = raw.get("description")
    if isinstance(desc, str) and desc:
        out["description"] = desc
    return out


def _had_activity(http_client: HttpClient, access_token: str, project_id: str, service_key: str, moment: datetime) -> bool:
    """Whether any key metric of the service has data in the history Cloud Monitoring keeps."""
    url = f"{CLOUD_MONITORING_BASE}/projects/{project_id}/timeSeries"
    for entry in _CURATED_METRICS[service_key]:
        try:
            payload = _api_request(http_client, "GET", url, access_token, params={
                "filter": _build_monitoring_filter(entry["metric"], None),
                "interval.startTime": _iso(moment - HISTORY),
                "interval.endTime": _iso(moment),
                "view": "HEADERS",
                "pageSize": "1",
            })
        except FirebaseApiError as error:
            # Google answers 403 to the history of a product the project never set up (Hosting without a site):
            # that product is simply not used, and the rest of the project can still be read.
            if error.code != "forbidden":
                raise
            continue
        if payload.get("timeSeries"):
            return True
    return False


def discover(
    connection: Mapping[str, Any],
    *,
    access_token: str,
    http_client: HttpClient,
    now: datetime | None = None,
    max_pages: int = 5,
) -> list[dict[str, Any]]:
    """Discover active Firebase services via Firebase Management API and Cloud Monitoring."""
    conn_id, project_id = _validate_connection(connection)
    moment = _utc_moment(now)
    fetched_at = _iso(moment)

    # Verify Firebase project state through paginated Firebase Management API.
    matched_project: Mapping[str, Any] | None = None
    page_token: str | None = None
    for _ in range(max_pages):
        params = {"pageToken": page_token} if page_token else None
        payload = _api_request(http_client, "GET", FIREBASE_PROJECTS_URL, access_token, params=params)
        raw_results = payload.get("results")
        if raw_results is not None and not isinstance(raw_results, list):
            raise FirebaseApiError("malformed_payload", "Firebase projects 'results' must be a list")
        for proj in raw_results or []:
            if isinstance(proj, Mapping) and proj.get("projectId") == project_id:
                matched_project = proj
                break
        if matched_project is not None:
            break
        next_tok = payload.get("nextPageToken")
        if not isinstance(next_tok, str) or not next_tok:
            break
        page_token = next_tok

    if matched_project is None:
        raise FirebaseApiError("project_not_found", "Firebase project not found or not accessible")

    health = _map_project_health(matched_project.get("state"))

    # activeOnly keeps the metrics with data in about the last 25 hours; without it Google lists every metric it
    # offers, used or not. A service that was used before that stays listed, with its health unknown.
    found_services: dict[str, str] = {}
    descriptors_url = f"{CLOUD_MONITORING_BASE}/projects/{project_id}/metricDescriptors"
    for svc_key, (_, metric_prefix) in _SERVICE_META.items():
        params = {"filter": f'metric.type = starts_with("{metric_prefix}")', "activeOnly": "true"}
        raw_descs = _api_request(http_client, "GET", descriptors_url, access_token, params=params).get("metricDescriptors")
        if raw_descs is not None and not isinstance(raw_descs, list):
            raise FirebaseApiError("malformed_payload", "Cloud Monitoring 'metricDescriptors' must be a list")
        if any(isinstance(item, Mapping) and str(item.get("type")).startswith(metric_prefix) for item in raw_descs or []):
            found_services[svc_key] = health
        elif _had_activity(http_client, access_token, project_id, svc_key, moment):
            found_services[svc_key] = "unknown"

    services: list[dict[str, Any]] = []
    for svc_key, (display_name, _) in _SERVICE_META.items():
        if svc_key not in found_services:
            continue
        services.append({
            "id": f"{conn_id}:{svc_key}",
            "connectionId": conn_id,
            "provider": "firebase",
            "key": svc_key,
            "name": display_name,
            "resourceCount": 1,
            "health": found_services[svc_key],
            "curated": True,
            "provenance": {"origin": "real", "fetchedAt": fetched_at},
        })
    return services


def list_service_metrics(
    connection: Mapping[str, Any],
    service_id: str,
    *,
    access_token: str,
    http_client: HttpClient,
    max_pages: int = 5,
) -> list[dict[str, Any]]:
    """List curated and generic MetricDescriptors for a Firebase service."""
    conn_id, project_id = _validate_connection(connection)
    prefix = f"{conn_id}:"
    if not isinstance(service_id, str) or not service_id.startswith(prefix):
        raise ValueError("service_id does not belong to connection")
    service_key = service_id[len(prefix):]
    if service_key not in _SERVICE_META:
        raise ValueError("invalid Firebase service_id")

    _, metric_prefix = _SERVICE_META[service_key]
    descriptors_url = f"{CLOUD_MONITORING_BASE}/projects/{project_id}/metricDescriptors"
    order_idx = {
        entry["metric"]: idx for idx, entry in enumerate(_CURATED_METRICS.get(service_key, []))
    }

    seen: dict[str, dict[str, Any]] = {}
    page_token: str | None = None
    for _ in range(max_pages):
        params: dict[str, str] = {"filter": f'metric.type = starts_with("{metric_prefix}")'}
        if page_token:
            params["pageToken"] = page_token
        payload = _api_request(http_client, "GET", descriptors_url, access_token, params=params)
        raw_descs = payload.get("metricDescriptors")
        if raw_descs is not None and not isinstance(raw_descs, list):
            raise FirebaseApiError("malformed_payload", "Cloud Monitoring 'metricDescriptors' must be a list")
        for item in raw_descs or []:
            if not isinstance(item, Mapping):
                continue
            mtype = item.get("type")
            if not isinstance(mtype, str) or not mtype.startswith(metric_prefix):
                continue
            seen[mtype] = _build_descriptor(conn_id, service_key, mtype, item)
        next_tok = payload.get("nextPageToken")
        if not isinstance(next_tok, str) or not next_tok:
            break
        page_token = next_tok

    return sorted(
        seen.values(),
        key=lambda d: (
            0 if d["curated"] else 1,
            order_idx.get(d["ref"]["metric"], len(order_idx)) if d["curated"] else 0,
            d["ref"]["metric"],
        ),
    )


def _escape_monitoring_str(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _build_monitoring_filter(metric_name: str, dimensions: Mapping[str, Any] | None) -> str:
    if not isinstance(metric_name, str) or not _SAFE_METRIC_RE.match(metric_name):
        raise ValueError("MetricRef metric contains unsupported characters")
    clauses = [f'metric.type = "{metric_name}"']
    if dimensions:
        for k, v in sorted(dimensions.items()):
            if not isinstance(k, str) or not _SAFE_LABEL_KEY_RE.match(k) or not isinstance(v, str):
                raise ValueError("MetricRef dimensions must have safe string keys and string values")
            clauses.append(f'metric.labels.{k} = "{_escape_monitoring_str(v)}"')
    return " AND ".join(clauses)


def _extract_typed_value(value_obj: Any) -> float:
    if not isinstance(value_obj, Mapping):
        raise FirebaseApiError("malformed_payload", "Cloud Monitoring point value must be an object")
    if "doubleValue" in value_obj:
        raw = value_obj["doubleValue"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise FirebaseApiError("malformed_payload", "Invalid doubleValue in Cloud Monitoring point")
        num = float(raw)
    elif "int64Value" in value_obj:
        raw = value_obj["int64Value"]
        if isinstance(raw, bool):
            raise FirebaseApiError("malformed_payload", "Invalid int64Value in Cloud Monitoring point")
        try:
            num = float(raw)
        except (TypeError, ValueError):
            raise FirebaseApiError("malformed_payload", "Invalid int64Value in Cloud Monitoring point") from None
    elif "distributionValue" in value_obj and isinstance(value_obj["distributionValue"], Mapping):
        raw = value_obj["distributionValue"].get("mean")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise FirebaseApiError("malformed_payload", "Invalid distribution mean in Cloud Monitoring point")
        num = float(raw)
    else:
        raise FirebaseApiError("malformed_payload", "Unsupported value type in Cloud Monitoring point")

    if not math.isfinite(num):
        raise FirebaseApiError("malformed_payload", "Non-finite metric value in Cloud Monitoring point")
    return num


def _aggregate_values(values: list[float], stat: str) -> float:
    if stat in ("Sum", "SampleCount"):
        return sum(values)
    if stat == "Maximum":
        return max(values)
    if stat == "Minimum":
        return min(values)
    return sum(values) / len(values)


def query(
    refs: list[Mapping[str, Any]],
    from_dt: datetime,
    to_dt: datetime,
    *,
    connections: Mapping[str, Mapping[str, Any]],
    token_provider: Callable[[Mapping[str, Any]], str],
    http_client: HttpClient,
    period_seconds: int = 300,
    now: datetime | None = None,
    max_pages: int = 5,
) -> list[dict[str, Any]]:
    """Query Cloud Monitoring timeSeries and sort points chronologically ascending."""
    if not isinstance(refs, list) or not 1 <= len(refs) <= 20:
        raise ValueError("query requires 1 to 20 metric refs")
    if isinstance(period_seconds, bool) or not isinstance(period_seconds, int) or period_seconds < 60:
        raise ValueError("periodSeconds must be >= 60")
    from_utc = _utc_moment(from_dt)
    to_utc = _utc_moment(to_dt)
    if from_utc >= to_utc:
        raise ValueError("from_dt must precede to_dt")

    fetched_at = _iso(_utc_moment(now))
    start_iso = _iso(from_utc)
    end_iso = _iso(to_utc)

    results: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, Mapping):
            raise ValueError("invalid metric ref")
        conn_id = ref.get("connectionId")
        if not isinstance(conn_id, str) or conn_id not in connections:
            raise ValueError("unknown connectionId in MetricRef")
        connection = connections[conn_id]
        _, project_id = _validate_connection(connection)

        service_key = ref.get("service")
        metric_name = ref.get("metric")
        stat = ref.get("stat")
        if not isinstance(service_key, str) or service_key not in _SERVICE_META:
            raise ValueError("MetricRef requires a valid Firebase service")
        if not isinstance(stat, str) or stat not in _ALLOWED_STATS:
            raise ValueError("MetricRef requires a valid stat")

        monitoring_filter = _build_monitoring_filter(metric_name, ref.get("dimensions"))
        access_token = token_provider(connection)
        ts_url = f"{CLOUD_MONITORING_BASE}/projects/{project_id}/timeSeries"
        aligner = _ALIGNER_BY_STAT.get(stat, "ALIGN_MEAN")

        source_unit = (_curated(service_key, str(metric_name)) or {}).get("sourceUnit")
        buckets: dict[datetime, list[float]] = {}
        page_token: str | None = None
        for _ in range(max_pages):
            params: dict[str, str] = {
                "filter": monitoring_filter,
                "interval.startTime": start_iso,
                "interval.endTime": end_iso,
                "view": "FULL",
                "aggregation.alignmentPeriod": f"{period_seconds}s",
                "aggregation.perSeriesAligner": aligner,
            }
            if page_token:
                params["pageToken"] = page_token
            payload = _api_request(http_client, "GET", ts_url, access_token, params=params)
            raw_series = payload.get("timeSeries")
            if raw_series is not None and not isinstance(raw_series, list):
                raise FirebaseApiError("malformed_payload", "Cloud Monitoring 'timeSeries' must be a list")
            for ts_item in raw_series or []:
                if not isinstance(ts_item, Mapping):
                    raise FirebaseApiError("malformed_payload", "Invalid timeSeries entry")
                source_unit = ts_item.get("unit") or source_unit
                raw_points = ts_item.get("points")
                if raw_points is None:
                    continue
                if not isinstance(raw_points, list):
                    raise FirebaseApiError("malformed_payload", "timeSeries 'points' must be a list")
                for pt in raw_points:
                    if not isinstance(pt, Mapping) or not isinstance(pt.get("interval"), Mapping):
                        raise FirebaseApiError("malformed_payload", "Cloud Monitoring point missing interval")
                    raw_time = pt["interval"].get("endTime") or pt["interval"].get("startTime")
                    pt_dt = _parse_iso(raw_time)
                    if not from_utc <= pt_dt <= to_utc:
                        continue
                    val = _extract_typed_value(pt.get("value"))
                    buckets.setdefault(pt_dt, []).append(val)

            next_tok = payload.get("nextPageToken")
            if not isinstance(next_tok, str) or not next_tok:
                break
            page_token = next_tok

        # SampleCount counts points, whatever unit they have.
        unit, scale = _convert_unit(source_unit) if stat != "SampleCount" else ("Count", 1.0)
        # Cloud Monitoring returns points newest-first; sort chronologically ascending for the contract.
        ordered_points = [
            {"t": _iso(ts_dt), "v": _aggregate_values(vals, stat) * scale}
            for ts_dt, vals in sorted(buckets.items(), key=lambda pair: pair[0])
        ]
        descriptor = _build_descriptor(conn_id, service_key, str(metric_name))
        results.append({
            "ref": dict(ref),
            "label": descriptor["label"],
            "unit": unit if source_unit or stat == "SampleCount" else descriptor["unit"],
            "periodSeconds": period_seconds,
            "points": ordered_points,
            "provenance": {"origin": "real", "fetchedAt": fetched_at},
        })
    return results


def _log_level_from_entry(entry: Mapping[str, Any]) -> str:
    raw_sev = entry.get("severity")
    if isinstance(raw_sev, str):
        upper = raw_sev.strip().upper()
        if upper in ("ERROR", "CRITICAL", "ALERT", "EMERGENCY"):
            return "error"
        if upper == "WARNING":
            return "warn"
    return "info"


def _log_service_from_entry(entry: Mapping[str, Any], default_service: str | None) -> str:
    resource_type = str((entry.get("resource") or {}).get("type") or "")
    log_name = str(entry.get("logName") or "")
    audit = entry.get("protoPayload")
    audited = str(audit.get("serviceName") or "") if isinstance(audit, Mapping) else ""
    combined = f"{resource_type} {log_name} {audited}".lower()
    if "firestore" in combined or "datastore" in combined:
        return "firebase/firestore"
    if "hosting" in combined:
        return "firebase/hosting"
    if "identitytoolkit" in combined or "firebaseauth" in combined:
        return "firebase/auth"
    if "function" in combined or "cloud_run" in combined:
        return "firebase/functions"
    return default_service or "firebase/functions"


def _extract_log_message(entry: Mapping[str, Any]) -> str:
    text = entry.get("textPayload")
    if isinstance(text, str) and text.strip():
        return text
    json_payload = entry.get("jsonPayload")
    if isinstance(json_payload, Mapping) and json_payload:
        for key in ("message", "msg", "error"):
            val = json_payload.get(key)
            if isinstance(val, str) and val.strip():
                return val
        return json.dumps(json_payload, ensure_ascii=False, separators=(",", ":"))
    proto_payload = entry.get("protoPayload")
    if isinstance(proto_payload, Mapping) and proto_payload:
        method = proto_payload.get("methodName")
        status_msg = (
            proto_payload.get("status", {}).get("message")
            if isinstance(proto_payload.get("status"), Mapping)
            else None
        )
        if isinstance(method, str) and isinstance(status_msg, str) and status_msg:
            return f"{method}: {status_msg}"
        if isinstance(method, str) and method:
            return method
        return json.dumps(proto_payload, ensure_ascii=False, separators=(",", ":"))
    return ""


def logs(
    connection: Mapping[str, Any],
    *,
    access_token: str,
    http_client: HttpClient,
    service: str | None = None,
    level: str | None = None,
    limit: int = 50,
    now: datetime | None = None,
    lookback_minutes: int = 60,
    max_pages: int = 5,
) -> list[dict[str, Any]]:
    """Read recent redacted LogEntries from Cloud Logging (paginating empty pages with nextPageToken)."""
    conn_id, project_id = _validate_connection(connection)
    if service is not None and service not in _SERVICE_META:
        raise ValueError("service must be a valid Firebase service key")
    if level is not None and level not in ("error", "warn", "info"):
        raise ValueError("level must be error, warn or info")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    if isinstance(lookback_minutes, bool) or not isinstance(lookback_minutes, int) or not 1 <= lookback_minutes <= 1440:
        raise ValueError("lookback_minutes must be between 1 and 1440")
    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or not 1 <= max_pages <= 10:
        raise ValueError("max_pages must be between 1 and 10")

    moment = _utc_moment(now)
    fetched_at = _iso(moment)
    start_iso = _iso(moment - timedelta(minutes=lookback_minutes))

    filter_parts = [f'timestamp >= "{start_iso}"', f'timestamp <= "{fetched_at}"']
    if service is not None:
        filter_parts.append(_SERVICE_LOG_FILTERS[service])
    if level == "error":
        filter_parts.append("severity>=ERROR")
    elif level == "warn":
        filter_parts.append("severity=WARNING")
    elif level == "info":
        filter_parts.append("severity=(DEFAULT OR DEBUG OR INFO OR NOTICE)")
    log_filter = " AND ".join(filter_parts)

    collected: list[tuple[datetime, dict[str, Any]]] = []
    page_token: str | None = None
    for _ in range(max_pages):
        body: dict[str, Any] = {
            "resourceNames": [f"projects/{project_id}"],
            "filter": log_filter,
            "orderBy": "timestamp desc",
            "pageSize": min(limit, 500),
        }
        if page_token:
            body["pageToken"] = page_token
        payload = _api_request(http_client, "POST", CLOUD_LOGGING_ENTRIES_URL, access_token, json_body=body)
        if "entries" in payload and not isinstance(payload.get("entries"), list):
            raise FirebaseApiError("malformed_payload", "Cloud Logging 'entries' must be a list")

        for item in payload.get("entries") or []:
            if not isinstance(item, Mapping):
                raise FirebaseApiError("malformed_payload", "Cloud Logging entry must be an object")
            raw_msg = _extract_log_message(item)
            if not raw_msg:
                continue
            entry_level = _log_level_from_entry(item)
            if level is not None and entry_level != level:
                continue
            entry_service = _log_service_from_entry(item, service)
            if service is not None and entry_service != service:
                continue
            ts_dt = _parse_iso(item.get("timestamp") or item.get("receiveTimestamp"))
            collected.append((
                ts_dt,
                {
                    "connectionId": conn_id,
                    "service": entry_service,
                    "at": _iso(ts_dt),
                    "level": entry_level,
                    "message": _redact(raw_msg),
                    "provenance": {"origin": "real", "fetchedAt": fetched_at},
                },
            ))

        if len(collected) >= limit:
            break
        next_tok = payload.get("nextPageToken")
        if not isinstance(next_tok, str) or not next_tok:
            break
        page_token = next_tok

    collected.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in collected[:limit]]
