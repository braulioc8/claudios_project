"""Check request bodies against the shapes of contract/openapi.yaml before using them."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import math
import re
from typing import Any

from backend.shared.redaction import redact_message

STATS = ("Sum", "Average", "Minimum", "Maximum", "SampleCount", "p50", "p90", "p95", "p99")
MAX_POINTS = 1500   # per series: keeps one public request from reading months of data
MAX_ALERT_WINDOW_MINUTES = 1500
MAX_ALERT_NAME_LENGTH = 100
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class Invalid(ValueError):
    """The message is shown to the user."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise Invalid(message)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _ref(ref: Any) -> None:
    _need(isinstance(ref, dict) and all(_text(ref.get(k)) for k in ("connectionId", "service", "metric")),
          "La métrica necesita connectionId, service y metric.")
    _need(ref.get("stat") in STATS, "La estadística de la métrica no es válida.")
    _need("region" not in ref or _text(ref["region"]), "La región de la métrica no es válida.")
    dimensions = ref.get("dimensions", {})
    _need(isinstance(dimensions, dict) and all(isinstance(v, str) for v in dimensions.values()),
          "Las dimensiones de la métrica no son válidas.")


def alert_rule(body: Any) -> dict[str, Any]:
    _need(isinstance(body, dict), "La regla debe ser un objeto JSON.")
    raw_name = body.get("name")
    _need(_text(raw_name), "La regla necesita un nombre.")
    name = " ".join(raw_name.split())
    _need(len(name) <= MAX_ALERT_NAME_LENGTH, f"El nombre no puede superar {MAX_ALERT_NAME_LENGTH} caracteres.")
    _need(redact_message(name) == name, "El nombre no puede contener correos, credenciales ni identificadores sensibles.")
    target = body.get("target")
    kind = target.get("kind") if isinstance(target, dict) else None
    _need(kind in ("metric", "cost"), "La regla debe vigilar una métrica o un costo.")
    if kind == "metric":
        _ref(target.get("ref"))
    else:
        _need(target.get("scope") == "month-to-date", "El alcance del costo no es válido.")
        _need("connectionId" not in target or _text(target["connectionId"]), "La conexión no es válida.")
    limit = body.get("threshold")
    _need(isinstance(limit, dict) and limit.get("op") in ("gt", "lt"), "El umbral necesita op: gt o lt.")
    value, window = limit.get("value"), limit.get("windowMinutes")
    _need(type(value) in (int, float) and math.isfinite(value), "El valor del umbral debe ser un número.")
    _need(type(window) is int and 1 <= window <= MAX_ALERT_WINDOW_MINUTES,
          f"La ventana debe estar entre 1 y {MAX_ALERT_WINDOW_MINUTES} minutos.")
    notify = body.get("notify")
    _need(isinstance(notify, list) and all(isinstance(e, str) and _EMAIL.fullmatch(e) for e in notify),
          "notify debe ser una lista de correos.")
    _need(isinstance(body.get("enabled"), bool), "enabled debe ser true o false.")
    return {"name": name, **{k: body[k] for k in ("target", "threshold", "notify", "enabled")}}


def dashboard(body: Any) -> dict[str, Any]:
    widgets = body.get("widgets") if isinstance(body, dict) else None
    _need(isinstance(widgets, list) and len(widgets) <= 100, "El tablero necesita una lista de widgets (máximo 100).")
    for widget in widgets:
        _need(isinstance(widget, dict) and _text(widget.get("id")) and _text(widget.get("title")),
              "Cada widget necesita id y title.")
        _need(widget.get("kind") in ("metric", "cost", "alerts", "logs"), "El tipo de widget no es válido.")
        refs = widget.get("refs", [])
        _need(isinstance(refs, list), "refs debe ser una lista de métricas.")
        for ref in refs:
            _ref(ref)
    return {"widgets": widgets}


def metric_query(body: Any) -> list[dict[str, Any]]:
    refs = body.get("refs") if isinstance(body, dict) else None
    _need(isinstance(refs, list) and 1 <= len(refs) <= 20, "La consulta necesita de 1 a 20 métricas.")
    for ref in refs:
        _ref(ref)
    _need(_text(body.get("from")) and _text(body.get("to")), "La consulta necesita from y to.")
    return refs


def _moment(value: Any) -> datetime:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        moment = None
    _need(moment is not None and moment.tzinfo is not None, "from y to deben ser fechas con hora y zona horaria.")
    return moment


def metric_range(body: dict[str, Any]) -> tuple[datetime, datetime, int]:
    start, end, period = _moment(body.get("from")), _moment(body.get("to")), body.get("periodSeconds", 300)
    _need(type(period) is int and period >= 60 and period % 60 == 0, "periodSeconds debe ser un múltiplo de 60.")
    _need(start < end, "from debe ser anterior a to.")
    _need((end - start).total_seconds() / period <= MAX_POINTS, "El rango es muy largo para ese periodSeconds.")
    return start, end, period


def cost_range(start: Any, end: Any) -> tuple[date, date]:
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise Invalid("Los costos necesitan from y to con la forma AAAA-MM-DD.") from None
    _need(first <= last, "from no puede ser posterior a to.")
    return first, last


def is_current_month(first: date, last: date, today: date) -> bool:
    """The month up to today, allowing for a browser whose date is one day away from UTC."""
    return first == last.replace(day=1) and abs(last - today) <= timedelta(days=1)


def log_level(value: Any) -> str | None:
    """Validate the optional log-level query parameter before selecting a data source."""
    _need(value is None or value in ("error", "warn", "info"), "El nivel de registro no es válido.")
    return value
