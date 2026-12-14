"""What the assistant can look up: the public reads of our own API, reduced to what fits in a prompt.

Sums and differences are done here, because a language model gets arithmetic wrong.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping

TEAM_TIME = timezone(timedelta(hours=-6))   # the contract does not carry the person's time zone
MAX_METRICS, MAX_LOGS, MAX_TEXT = 6, 20, 300
_LEVELS, _PERIODS = ("error", "warn", "info"), ("month", "week")


class BadCall(ValueError):
    """The model asked for something that does not exist; the message goes back to it."""


def _spec(name: str, description: str, properties: dict[str, Any] | None = None,
          required: tuple[str, ...] = ()) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties or {}}
    if required:
        schema["required"] = list(required)
    return {"toolSpec": {"name": name, "description": description, "inputSchema": {"json": schema}}}


SPECS = [
    _spec("list_services", "Servicios en uso, con su serviceId, salud y costo del mes. Empieza por aquí si no sabes "
                           "a qué servicio se refiere la pregunta."),
    _spec("compare_costs", "Gasto por servicio comparado con el periodo anterior equivalente. Solo hay costos de AWS.",
          {"period": {"type": "string", "enum": list(_PERIODS),
                      "description": "month: este mes contra los mismos días del mes pasado. "
                                     "week: los últimos 7 días completos contra los 7 anteriores."}}, ("period",)),
    _spec("read_metrics", "Métricas principales de un servicio en las últimas horas: total, promedio, máximo y cuándo "
                          "ocurrió, y sus valores a lo largo del tiempo. Úsala para saber qué falló y a qué hora.",
          {"serviceId": {"type": "string", "description": "El serviceId exacto que devolvió list_services."},
           "hours": {"type": "integer", "description": "Cuántas horas hacia atrás, de 1 a 72."}}, ("serviceId", "hours")),
    _spec("read_logs", "Registros recientes. En AWS solo cubren la última hora: para algo anterior usa read_metrics.",
          {"service": {"type": "string", "description": "Opcional: el campo key del servicio, como AWS/Lambda."},
           "level": {"type": "string", "enum": list(_LEVELS)}}),
    _spec("list_alerts", "Alertas que se dispararon o se resolvieron, y las reglas que las vigilan."),
]


def _local(moment: str) -> str:
    return datetime.fromisoformat(moment).astimezone(TEAM_TIME).strftime("%Y-%m-%d %H:%M")


def _pick(item: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {key: item[key] for key in keys if key in item}


class Tools:
    """One question's lookups. Remembers which metrics were read, to cite them in the answer."""

    def __init__(self, read: Callable[[str, dict[str, str]], Any], query: Callable[[dict[str, Any]], Any],
                 now: datetime, demo: bool) -> None:
        self._read, self._query, self._now, self._demo = read, query, now, demo
        self.references: list[dict[str, Any]] = []
        self._cost_comparisons = 0

    def run(self, name: str, request: Mapping[str, Any]) -> Any:
        known = {spec["toolSpec"]["name"] for spec in SPECS}
        if name not in known or not isinstance(request, Mapping):
            raise BadCall("Esa herramienta no existe.")
        return getattr(self, name)(request)

    def list_services(self, _: Mapping[str, Any]) -> Any:
        return [{"serviceId": s["id"], **_pick(s, "key", "name", "provider", "region", "health", "monthToDateCostUsd")}
                for s in self._read("services", {})]

    def compare_costs(self, request: Mapping[str, Any]) -> Any:
        """Only these four ranges can be asked for: each new one is a paid call to Cost Explorer."""
        today = self._now.date()
        if request.get("period") == "month":
            first, last = today.replace(day=1), today
            before_last = min(first - timedelta(days=1), (first - timedelta(days=1)).replace(day=1)
                              + timedelta(days=today.day - 1))
            before = before_last.replace(day=1), before_last
        elif request.get("period") == "week":   # today is left out: it is incomplete and would look cheaper
            first, last = today - timedelta(days=7), today - timedelta(days=1)
            before = first - timedelta(days=7), first - timedelta(days=1)
        else:
            raise BadCall("period debe ser month o week.")
        if self._cost_comparisons >= 1:
            raise BadCall("Solo se permite una comparación de costos por pregunta.")
        self._cost_comparisons += 1
        if self._demo:
            spent = self._spent(first, last)
            return {"note": "Los datos de ejemplo no tienen un periodo anterior para comparar.",
                    "totalUsd": round(sum(spent.values()), 2),
                    "services": [{"service": k, "usd": round(v, 2)} for k, v in spent.items()]}
        spent, previous = self._spent(first, last), self._spent(*before)
        change = {k: spent.get(k, 0) - previous.get(k, 0) for k in {**spent, **previous}}
        return {"period": f"{first} a {last}", "previousPeriod": f"{before[0]} a {before[1]}",
                "totalUsd": round(sum(spent.values()), 2), "previousTotalUsd": round(sum(previous.values()), 2),
                "changeUsd": round(sum(change.values()), 2),
                "services": [{"service": k, "usd": round(spent.get(k, 0), 2), "previousUsd": round(previous.get(k, 0), 2),
                              "changeUsd": round(change[k], 2)}
                             for k in sorted(change, key=lambda k: -abs(change[k]))[:15]]}

    def _spent(self, first: Any, last: Any) -> dict[str, float]:
        total: dict[str, float] = defaultdict(float)
        for item in self._read("costs", {"from": first.isoformat(), "to": last.isoformat()}):
            total[item["service"]] += item["amountUsd"]
        return dict(sorted(total.items(), key=lambda pair: -pair[1]))

    def read_metrics(self, request: Mapping[str, Any]) -> Any:
        service_id, hours = request.get("serviceId"), request.get("hours")
        if not isinstance(service_id, str) or not isinstance(hours, (int, float)) or not 1 <= hours <= 72:
            raise BadCall("read_metrics necesita el serviceId de list_services y hours de 1 a 72.")
        hours = int(hours)
        metrics = self._read(f"services/{service_id}/metrics", {})[:MAX_METRICS]   # the curated ones come first
        if not metrics:
            return []
        # At most 24 values per metric, on round hours or minutes.
        period = next(p for p in (300, 900, 3600, 10800) if hours * 3600 / p <= 24)
        end = self._now.replace(second=0, microsecond=0)
        series = self._query({"refs": [m["ref"] for m in metrics], "from": (end - timedelta(hours=hours)).isoformat(),
                              "to": end.isoformat(), "periodSeconds": period})
        for one in series:
            if one["ref"] not in self.references:
                self.references.append(one["ref"])
        return [self._summary(one) for one in series]

    @staticmethod
    def _summary(series: Mapping[str, Any]) -> dict[str, Any]:
        about = {"metric": series["label"], "unit": series["unit"], "resource": series["ref"].get("dimensions", {})}
        points = sorted(series["points"], key=lambda point: datetime.fromisoformat(point["t"]))
        if not points:
            return {**about, "note": "Sin datos en ese periodo."}
        values, peak = [p["v"] for p in points], max(points, key=lambda p: p["v"])
        # Adding up averages or percentiles means nothing.
        total = {"total": round(sum(values), 4)} if series["ref"]["stat"] in ("Sum", "SampleCount") else {}
        return {**about, **total, "average": round(sum(values) / len(values), 4), "max": peak["v"],
                "maxAt": _local(peak["t"]), "values": {_local(p["t"]): round(p["v"], 4) for p in points[-24:]}}

    def read_logs(self, request: Mapping[str, Any]) -> Any:
        wanted = {k: v for k, v in _pick(request, "service", "level").items() if v}
        if wanted.get("level", "error") not in _LEVELS or not all(isinstance(v, str) for v in wanted.values()):
            raise BadCall("level debe ser error, warn o info.")
        return [{"at": _local(e["at"]), "service": e["service"], "level": e["level"], "message": e["message"][:MAX_TEXT]}
                for e in self._read("logs", {**wanted, "limit": str(MAX_LOGS)})]

    def list_alerts(self, _: Mapping[str, Any]) -> Any:
        rules = self._read("alert-rules", {})
        names = {rule.get("id"): rule["name"] for rule in rules}
        return {"events": [{"at": _local(a["at"]), "rule": names.get(a["ruleId"]),
                            **_pick(a, "state", "value", "threshold", "message")} for a in self._read("alerts", {})[:20]],
                "rules": [_pick(rule, "name", "threshold", "enabled") for rule in rules[:20]]}
