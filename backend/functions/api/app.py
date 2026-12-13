"""Routes of contract/openapi.yaml, independent of how they are served (Lambda or the local server).

Provider data comes from contract/fixtures/, whose provenance says `demo`. Alert rules and the dashboard are
stored for real; until something is saved, the example ones are returned.
"""
from __future__ import annotations

import hmac
import json
import pathlib
import uuid
from typing import Any, Mapping

from . import validation
from .store import Store

FIXTURES = pathlib.Path(__file__).resolve().parents[3] / "contract" / "fixtures"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _matches(item: Mapping[str, Any], wanted: Mapping[str, Any]) -> bool:
    return all(value is None or item.get(key) == value for key, value in wanted.items())


def _same_metric(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return (all(a.get(k) == b.get(k) for k in ("connectionId", "service", "metric", "stat", "region"))
            and a.get("dimensions", {}) == b.get("dimensions", {}))


def _json(body: str | None) -> Any:
    try:
        return json.loads(body or "")
    except ValueError:
        raise ApiError(400, "invalid_json", "El cuerpo debe ser JSON válido.") from None


class App:
    def __init__(self, store: Store, write_key: str) -> None:
        if not write_key:
            raise ValueError("a write key is required")
        self._store, self._key = store, write_key

    def handle(self, method: str, path: str, query: Mapping[str, str], body: str | None,
               key: str | None) -> tuple[int, Any]:
        """Answer one request with (status, JSON-ready body). `path` is already URL-decoded."""
        authorized = key is not None and hmac.compare_digest(key.encode(), self._key.encode())
        path = path.strip("/")
        try:
            if method == "GET":
                if path == "alerts":
                    from .alerts import read_alerts
                    return 200, read_alerts(self._store, query, aws=getattr(self, "_aws", None),
                                            demo_events=fixture("alerts"))
                return 200, self._read(path, query, authorized)
            if (method, path) == ("POST", "metrics/query"):
                refs = validation.metric_query(_json(body))
                return 200, [s for s in fixture("metrics-query") if any(_same_metric(s["ref"], r) for r in refs)]
            return self._write(method, path, body, authorized)
        except validation.Invalid as error:
            return 400, {"code": "invalid_request", "message": str(error)}
        except ApiError as error:
            return error.status, {"code": error.code, "message": error.message}

    def _read(self, path: str, query: Mapping[str, str], authorized: bool) -> Any:
        connection = {"connectionId": query.get("connectionId")}
        if path == "connections":
            return fixture("connections")
        if path == "services":
            return [s for s in fixture("services") if _matches(s, connection)]
        if path.startswith("services/") and path.endswith("/metrics"):   # the id itself contains "/" (AWS/Lambda)
            service_id = path[len("services/"):-len("/metrics")]
            service = next((s for s in fixture("services") if s["id"] == service_id), None)
            if service is None:
                raise ApiError(404, "not_found", "No existe un servicio con ese identificador.")
            wanted = {"connectionId": service["connectionId"], "service": service["key"]}
            return [m for m in fixture("service-metrics") if _matches(m["ref"], wanted)]
        if path == "costs":
            if not query.get("from") or not query.get("to"):
                raise ApiError(400, "invalid_request", "Los costos necesitan from y to.")
            return [c for c in fixture("costs") if _matches(c, connection)]
        if path == "logs":
            limit = query.get("limit", "50")
            if not (limit.isascii() and limit.isdigit() and 1 <= int(limit) <= 500):
                raise ApiError(400, "invalid_request", "limit debe estar entre 1 y 500.")
            wanted = {**connection, "service": query.get("service"), "level": query.get("level")}
            return [e for e in fixture("logs") if _matches(e, wanted)][:int(limit)]
        if path == "alerts":
            return [a for a in fixture("alerts") if _matches(a, {"state": query.get("state")})]
        if path == "dashboard":
            return self._store.get("dashboard") or fixture("dashboard")
        if path == "alert-rules":
            rules = self._store.list("rule#") or fixture("alert-rules")
            # Anyone can read the API: people's addresses are only shown to the team.
            return rules if authorized else [{**rule, "notify": []} for rule in rules]
        raise ApiError(404, "not_found", "Esa ruta no existe en la API.")

    def _write(self, method: str, path: str, body: str | None, authorized: bool) -> tuple[int, Any]:
        if not authorized:
            raise ApiError(401, "unauthorized", "Esta acción necesita la clave del equipo.")
        root, _, item_id = path.partition("/")
        if (method, path) == ("PUT", "dashboard"):
            saved = validation.dashboard(_json(body))
            self._store.put("dashboard", saved)
            return 200, saved
        if (method, path) == ("POST", "alert-rules"):
            rule = {"id": f"rule-{uuid.uuid4().hex}", **validation.alert_rule(_json(body))}
            self._store.put(f"rule#{rule['id']}", rule)
            return 201, rule
        if root == "alert-rules" and item_id and method in ("PUT", "DELETE"):
            return self._change_rule(method, item_id, body)
        if (method, root) in (("POST", "connections"), ("DELETE", "connections"), ("POST", "simulate"), ("POST", "copilot")):
            raise ApiError(501, "not_implemented", "Esta función todavía no está disponible.")
        raise ApiError(404, "not_found", "Esa ruta no existe en la API.")

    def _change_rule(self, method: str, rule_id: str, body: str | None) -> tuple[int, Any]:
        sk = f"rule#{rule_id}"
        missing = ApiError(404, "not_found", "No existe una regla con ese identificador.")
        if method == "DELETE":
            if not self._store.delete(sk):
                raise missing
            return 204, None
        rule = {"id": rule_id, **validation.alert_rule(_json(body))}
        if self._store.get(sk) is None:
            raise missing
        self._store.put(sk, rule)
        return 200, rule
