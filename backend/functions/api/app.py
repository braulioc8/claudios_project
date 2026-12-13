"""Routes of contract/openapi.yaml, independent of how they are served (Lambda or the local server).

Until an AWS account is connected, everything comes from contract/fixtures/, whose provenance says `demo`. Once one
is, every answer is real: examples are never mixed in, because alerts and widgets carry no provenance to tell them
apart. Alert rules and the dashboard are stored for real in both cases.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hmac
import json
import logging
import pathlib
import uuid
from typing import Any, Callable, Mapping

from backend.connectors.aws.auth import AwsConnectionError

from . import validation
from .aws import AwsAccounts
from .store import Store

log = logging.getLogger(__name__)

FIXTURES = pathlib.Path(__file__).resolve().parents[3] / "contract" / "fixtures"


_CONNECTION_PROBLEMS = {
    "access_denied": "AWS no nos dejó usar el rol. Si lo acabas de crear, espera un minuto y vuelve a intentar.",
    "external_id_not_enforced": "El rol no exige el identificador externo. Créalo con el enlace que te damos.",
    "throttled": "AWS está limitando las consultas. Intenta de nuevo en un momento.",
    "unavailable": "AWS no respondió. Intenta de nuevo en un momento.",
}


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


def _limit(query: Mapping[str, str]) -> int:
    limit = query.get("limit", "50")
    if not (limit.isascii() and limit.isdigit() and 1 <= int(limit) <= 500):
        raise ApiError(400, "invalid_request", "limit debe estar entre 1 y 500.")
    return int(limit)


def _ask(invalid: ApiError, call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call AWS. The connectors raise ValueError for a bad request and RuntimeError when the provider fails."""
    try:
        return call(*args, **kwargs)
    except ValueError as error:
        log.info("rejected request: %s", error)
        raise invalid from None
    except AwsConnectionError as error:
        log.warning("%s", error)
        raise ApiError(502, f"aws_{error.code}", _CONNECTION_PROBLEMS[error.code]) from None
    except RuntimeError:
        log.exception("provider failure")
        raise ApiError(502, "provider_failed", "No pudimos leer tu cuenta de AWS. Intenta de nuevo.") from None


class App:
    def __init__(self, store: Store, write_key: str, aws: AwsAccounts | None = None) -> None:
        if not write_key:
            raise ValueError("a write key is required")
        self._store, self._key, self._aws = store, write_key, aws

    def handle(self, method: str, path: str, query: Mapping[str, str], body: str | None,
               key: str | None) -> tuple[int, Any]:
        """Answer one request with (status, JSON-ready body). `path` is already URL-decoded."""
        if method == "OPTIONS":   # CORS preflight: the ANY route sends it here and API Gateway adds the headers
            return 204, None
        authorized = key is not None and hmac.compare_digest(key.encode(), self._key.encode())
        path = path.strip("/")
        try:
            if method == "GET":
                return 200, self._read(path, query, authorized)
            if (method, path) == ("POST", "metrics/query"):
                return 200, self._query(_json(body))
            return self._write(method, path, body, authorized)
        except validation.Invalid as error:
            return 400, {"code": "invalid_request", "message": str(error)}
        except ApiError as error:
            return error.status, {"code": error.code, "message": error.message}

    def _connected(self) -> list[dict[str, Any]]:
        return self._aws.connections() if self._aws else []

    def _query(self, body: Any) -> Any:
        refs = validation.metric_query(body)
        connected = self._connected()
        if not connected:
            return [s for s in fixture("metrics-query") if any(_same_metric(s["ref"], r) for r in refs)]
        invalid = ApiError(400, "invalid_request", "Alguna métrica no es de una cuenta o región conectada.")
        return _ask(invalid, self._aws.query, connected, refs, *validation.metric_range(body))

    def _read(self, path: str, query: Mapping[str, str], authorized: bool) -> Any:
        connected = self._connected()
        if path == "dashboard":
            return self._store.get("dashboard") or ({"widgets": []} if connected else fixture("dashboard"))
        if path == "alert-rules":
            rules = self._store.list("rule#") or ([] if connected else fixture("alert-rules"))
            # Anyone can read the API: people's addresses are only shown to the team.
            return rules if authorized else [{**rule, "notify": []} for rule in rules]
        if path == "alerts":   # real ones arrive with the evaluator (#31)
            return [] if connected else [a for a in fixture("alerts") if _matches(a, {"state": query.get("state")})]
        if path == "connections":
            return connected or fixture("connections")
        return self._read_accounts(connected, path, query, authorized) if connected else self._read_demo(path, query)

    def _read_accounts(self, connected: list[dict[str, Any]], path: str, query: Mapping[str, str],
                       authorized: bool) -> Any:
        chosen = [c for c in connected if _matches(c, {"id": query.get("connectionId")})]
        invalid = ApiError(400, "invalid_request", "La consulta no es válida.")
        if path == "services":
            return _ask(invalid, self._aws.services, chosen)
        if path.startswith("services/") and path.endswith("/metrics"):   # the id itself contains "/" (AWS/Lambda)
            service_id = path[len("services/"):-len("/metrics")]
            missing = ApiError(404, "not_found", "No existe un servicio con ese identificador.")
            owner = next((c for c in connected if service_id.startswith(f"{c['id']}:")), None)
            if owner is None:
                raise missing
            return _ask(missing, self._aws.service_metrics, owner, service_id)
        if path == "costs":
            first, last = validation.cost_range(query.get("from"), query.get("to"))
            today = datetime.now(timezone.utc).date()
            if not authorized and not validation.is_current_month(first, last, today):
                # Cost Explorer charges for every new range, and anyone can read the API.
                raise ApiError(401, "unauthorized", "Ver otro periodo que no sea este mes necesita la clave del equipo.")
            return _ask(invalid, self._aws.costs, chosen, first, min(last, today))
        if path == "logs":
            return _ask(invalid, self._aws.logs, chosen, service=query.get("service"), level=query.get("level"),
                        limit=_limit(query))
        raise ApiError(404, "not_found", "Esa ruta no existe en la API.")

    def _read_demo(self, path: str, query: Mapping[str, str]) -> Any:
        connection = {"connectionId": query.get("connectionId")}
        if path == "services":
            return [s for s in fixture("services") if _matches(s, connection)]
        if path.startswith("services/") and path.endswith("/metrics"):
            service_id = path[len("services/"):-len("/metrics")]
            service = next((s for s in fixture("services") if s["id"] == service_id), None)
            if service is None:
                raise ApiError(404, "not_found", "No existe un servicio con ese identificador.")
            wanted = {"connectionId": service["connectionId"], "service": service["key"]}
            return [m for m in fixture("service-metrics") if _matches(m["ref"], wanted)]
        if path == "costs":
            validation.cost_range(query.get("from"), query.get("to"))
            return [c for c in fixture("costs") if _matches(c, connection)]
        if path == "logs":
            wanted = {**connection, "service": query.get("service"), "level": query.get("level")}
            return [e for e in fixture("logs") if _matches(e, wanted)][:_limit(query)]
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
        if root == "connections" and self._aws:
            answer = self._change_connection(method, item_id, body)
            if answer:
                return answer
        if (method, root) in (("POST", "connections"), ("DELETE", "connections"), ("POST", "simulate"), ("POST", "copilot")):
            raise ApiError(501, "not_implemented", "Esta función todavía no está disponible.")
        raise ApiError(404, "not_found", "Esa ruta no existe en la API.")

    def _change_connection(self, method: str, item_id: str, body: str | None) -> tuple[int, Any] | None:
        """AWS accounts; None for what does not exist yet (Supabase and Firebase)."""
        if method == "DELETE" and item_id:
            if not self._aws.remove(item_id):
                raise ApiError(404, "not_found", "No existe una cuenta conectada con ese identificador.")
            return 204, None
        if (method, item_id) not in (("POST", "aws/start"), ("POST", "aws")):
            return None
        if not self._aws.can_connect:
            raise ApiError(503, "not_configured", "Falta configurar la plantilla para conectar cuentas de AWS.")
        invalid = ApiError(400, "invalid_request", "Revisa el ARN del rol, el nombre y las regiones. Si pasó más de "
                                                   "una hora desde que abriste el enlace, empieza de nuevo.")
        if item_id == "aws/start":
            return 200, self._aws.start()
        request = _json(body)
        if not isinstance(request, dict):
            raise invalid
        return 201, _ask(invalid, self._aws.register, request)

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
