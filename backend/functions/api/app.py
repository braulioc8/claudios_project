"""Routes of contract/openapi.yaml, independent of how they are served (Lambda or the local server).

Until an account is connected, everything comes from contract/fixtures/, whose provenance says `demo`. Once one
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

from ..chaos.simulator import (
    InvalidSimulation,
    SimulationConfigurationError,
    SimulationCoolingDown,
    SimulationStartError,
    UnsupportedSimulation,
    validate_scenario,
)
from backend.functions.copilot.assistant import Assistant, CopilotError
from . import validation
from .accounts import Accounts, explain
from .store import Store
from backend.shared.redaction import redact_message

log = logging.getLogger(__name__)

FIXTURES = pathlib.Path(__file__).resolve().parents[3] / "contract" / "fixtures"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.details = dict(details or {})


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
    except RuntimeError as error:
        log.exception("provider failure")
        raise ApiError(502, *explain(error)) from None


class App:
    def __init__(self, store: Store, write_key: str, accounts: Accounts | None = None, dashboard_url: str = "",
                 *, alert_email: str | None = None, copilot: Assistant | None = None,
                 simulator: Callable[[str, str | None], Mapping[str, str]] | None = None) -> None:
        if not write_key:
            raise ValueError("a write key is required")
        self._store, self._key, self._accounts, self._dashboard_url = store, write_key, accounts, dashboard_url
        self._alert_email = alert_email
        self._copilot, self._simulator = copilot, simulator

    def handle(self, method: str, path: str, query: Mapping[str, str], body: str | None,
               key: str | None, caller_function_arn: str | None = None) -> tuple[int, Any]:
        """Answer one request with (status, JSON-ready body). `path` is already URL-decoded."""
        if method == "OPTIONS":   # CORS preflight: the ANY route sends it here and API Gateway adds the headers
            return 204, None
        authorized = key is not None and hmac.compare_digest(key.encode(), self._key.encode())
        path = path.strip("/")
        try:
            parts = path.split("/")
            if method == "GET" and len(parts) == 3 and (parts[0], parts[2]) == ("connections", "callback"):
                return self._finish_connection(parts[1], query)
            if method == "GET":
                return 200, self._read(path, query, authorized)
            if (method, path) == ("POST", "metrics/query"):
                return 200, self._query(_json(body))
            if (method, path) == ("POST", "copilot"):
                return 200, self._ask_copilot(_json(body), authorized)
            return self._write(method, path, body, authorized, caller_function_arn)
        except validation.Invalid as error:
            return 400, {"code": "invalid_request", "message": str(error)}
        except CopilotError as error:
            return error.status, {"code": error.code, "message": error.message}
        except ApiError as error:
            return error.status, {"code": error.code, "message": error.message, **error.details}

    def _connected(self) -> list[dict[str, Any]]:
        return self._accounts.connections() if self._accounts else []

    def _query(self, body: Any) -> Any:
        refs = validation.metric_query(body)
        connected = self._connected()
        if not connected:
            return [s for s in fixture("metrics-query") if any(_same_metric(s["ref"], r) for r in refs)]
        invalid = ApiError(400, "invalid_request", "Alguna métrica no es de una cuenta o región conectada.")
        return _ask(invalid, self._accounts.query, connected, refs, *validation.metric_range(body))

    def _ask_copilot(self, body: Any, authorized: bool) -> Any:
        """Answer under the same read authorization rules as the direct API routes."""
        if self._copilot is None:
            raise ApiError(503, "not_configured", "El copiloto no está configurado en este despliegue.")
        return self._copilot.answer(
            body, query=self._query, demo=not self._connected(),
            # The assistant observes the same access rules as direct reads. Historical costs need the team key.
            read=lambda path, query: self._read(path, query, authorized=authorized),
            explain=lambda error: getattr(error, "message", str(error))
            if isinstance(error, (ApiError, validation.Invalid)) else None)

    def _read(self, path: str, query: Mapping[str, str], authorized: bool) -> Any:
        connected = self._connected()
        if path == "dashboard":
            return self._store.get("dashboard") or ({"widgets": []} if connected else fixture("dashboard"))
        if path == "alert-rules":
            rules = self._store.list("rule#") or ([] if connected else fixture("alert-rules"))
            # Anyone can read the API: people's addresses are only shown to the team.
            return [
                {**rule,
                 "name": redact_message(rule["name"]) if isinstance(rule.get("name"), str) else "Regla",
                 **({} if authorized else {"notify": []})}
                for rule in rules
            ]
        if path == "alerts":
            from .alerts import read_alerts
            return read_alerts(self._store, query, connected=bool(connected), demo_events=fixture("alerts"))
        if path == "connections":
            return [{k: v for k, v in c.items() if k != "externalAccountId"} for c in connected] or fixture("connections")
        return self._read_accounts(connected, path, query, authorized) if connected else self._read_demo(path, query)

    def _read_accounts(self, connected: list[dict[str, Any]], path: str, query: Mapping[str, str],
                       authorized: bool) -> Any:
        chosen = [c for c in connected if _matches(c, {"id": query.get("connectionId")})]
        invalid = ApiError(400, "invalid_request", "La consulta no es válida.")
        if path == "services":
            return _ask(invalid, self._accounts.services, chosen)
        if path.startswith("services/") and path.endswith("/metrics"):   # the id itself contains "/" (AWS/Lambda)
            service_id = path[len("services/"):-len("/metrics")]
            missing = ApiError(404, "not_found", "No existe un servicio con ese identificador.")
            owner = next((c for c in connected if service_id.startswith(f"{c['id']}:")), None)
            if owner is None:
                raise missing
            return _ask(missing, self._accounts.service_metrics, owner, service_id)
        if path == "costs":
            first, last = validation.cost_range(query.get("from"), query.get("to"))
            today = datetime.now(timezone.utc).date()
            if not authorized and not validation.is_current_month(first, last, today):
                # Cost Explorer charges for every new range, and anyone can read the API.
                raise ApiError(401, "unauthorized", "Ver otro periodo que no sea este mes necesita la clave del equipo.")
            return _ask(invalid, self._accounts.costs, chosen, first, min(last, today))
        if path == "logs":
            return _ask(invalid, self._accounts.logs, chosen, service=query.get("service"), level=query.get("level"),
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

    def _write(self, method: str, path: str, body: str | None, authorized: bool,
               caller_function_arn: str | None = None) -> tuple[int, Any]:
        if not authorized:
            raise ApiError(401, "unauthorized", "Esta acción necesita la clave del equipo.")
        if method == "POST" and path == "simulate":
            return self._simulate(body, caller_function_arn)
        root, _, item_id = path.partition("/")
        if (method, path) == ("PUT", "dashboard"):
            saved = validation.dashboard(_json(body))
            self._store.put("dashboard", saved)
            return 200, saved
        if (method, path) == ("POST", "alert-rules"):
            rule = {"id": f"rule-{uuid.uuid4().hex}", **self._validated_alert_rule(_json(body))}
            self._store.put(f"rule#{rule['id']}", rule)
            return 201, rule
        if root == "alert-rules" and item_id and method in ("PUT", "DELETE"):
            return self._change_rule(method, item_id, body)
        if root == "connections" and self._accounts:
            return self._change_connection(method, item_id, body)
        if (method, root) in (("POST", "connections"), ("DELETE", "connections"), ("POST", "simulate")):
            raise ApiError(501, "not_implemented", "Esta función todavía no está disponible.")
        raise ApiError(404, "not_found", "Esa ruta no existe en la API.")

    def _simulate(self, body: str | None, caller_function_arn: str | None) -> tuple[int, Any]:
        request = _json(body)
        if not isinstance(request, dict):
            raise ApiError(400, "invalid_request", "Indica un escenario de simulación válido.")
        try:
            scenario = validate_scenario(request.get("scenario"))
        except UnsupportedSimulation as error:
            raise ApiError(400, "unsupported_scenario", str(error)) from None
        except InvalidSimulation as error:
            raise ApiError(400, "invalid_request", str(error)) from None
        if self._simulator is None:
            raise ApiError(503, "not_configured", "El simulador no está configurado en este despliegue.")
        try:
            result = self._simulator(scenario, caller_function_arn)
        except SimulationCoolingDown as error:
            raise ApiError(429, "cooldown", str(error)) from None
        except (UnsupportedSimulation, InvalidSimulation) as error:
            # Keep the integration boundary safe if a simulator implementation validates again.
            raise ApiError(400, "invalid_request", str(error)) from None
        except SimulationConfigurationError as error:
            raise ApiError(503, "not_configured", str(error)) from None
        except SimulationStartError as error:
            code = "simulation_partial" if error.effects_possible else "simulation_failed"
            details = {"accepted": error.accepted, "attempted": error.attempted,
                       "partial": error.partial, "reason": error.reason}
            raise ApiError(502, code, str(error), details) from None
        if not isinstance(result, Mapping) or result.get("scenario") != scenario:
            raise ApiError(502, "simulation_failed", "El simulador devolvió una respuesta no válida.")
        started_at = result.get("startedAt")
        try:
            parsed_started_at = datetime.fromisoformat(started_at.replace("Z", "+00:00")) \
                if isinstance(started_at, str) else None
        except ValueError:
            parsed_started_at = None
        if parsed_started_at is None or parsed_started_at.tzinfo is None or parsed_started_at.utcoffset() is None:
            raise ApiError(502, "simulation_failed", "El simulador devolvió una respuesta no válida.")
        return 202, {"scenario": scenario, "startedAt": started_at}

    def _finish_connection(self, provider: str, query: Mapping[str, str]) -> tuple[int, Any]:
        """Supabase or Google sent the browser back. It has no key, but only someone with it could start this.

        With a dashboard, the answer is (302, its address) instead of a JSON body.
        """
        if provider not in ("supabase", "firebase") or not self._accounts or not self._accounts.can_connect(provider):
            raise ApiError(404, "not_found", "Esa ruta no existe en la API.")
        code, message = "connected", "Cuenta conectada."
        try:
            self._accounts.finish(provider, query)
        except ValueError as error:
            log.warning("bad callback of %s: %s", provider, error)
            code, message = "invalid_state", "El enlace para conectar no es válido. Empieza de nuevo."
        except RuntimeError as error:
            log.warning("could not connect %s: %s", provider, error)
            code, message = explain(error, provider)
        if self._dashboard_url:
            return 302, f"{self._dashboard_url.rstrip('/')}/#/conectar?resultado={code}"
        return (200 if code == "connected" else 400), {"code": code, "message": message}

    def _change_connection(self, method: str, item_id: str, body: str | None) -> tuple[int, Any]:
        if method == "DELETE" and item_id:
            if not self._accounts.remove(item_id):
                raise ApiError(404, "not_found", "No existe una cuenta conectada con ese identificador.")
            return 204, None
        provider, _, action = item_id.partition("/")
        if method != "POST" or (provider, action) not in (
                ("aws", ""), ("aws", "start"), ("supabase", "start"), ("firebase", "start")):
            raise ApiError(404, "not_found", "Esa ruta no existe en la API.")
        if not self._accounts.can_connect(provider):
            raise ApiError(503, "not_configured", "Falta configurar este proveedor en el despliegue.")
        if action == "start":
            return 200, self._accounts.start(provider)
        invalid = ApiError(400, "invalid_request", "Revisa el ARN del rol, el nombre y las regiones. Si pasó más de "
                                                   "una hora desde que abriste el enlace, empieza de nuevo.")
        request = _json(body)
        if not isinstance(request, dict):
            raise invalid
        return 201, _ask(invalid, self._accounts.register_aws, request)

    def _change_rule(self, method: str, rule_id: str, body: str | None) -> tuple[int, Any]:
        sk = f"rule#{rule_id}"
        missing = ApiError(404, "not_found", "No existe una regla con ese identificador.")
        if method == "DELETE":
            if not self._store.delete(sk):
                raise missing
            return 204, None
        rule = {"id": rule_id, **self._validated_alert_rule(_json(body))}
        if self._store.get(sk) is None:
            raise missing
        self._store.put(sk, rule)
        return 200, rule

    def _validated_alert_rule(self, body: Any) -> dict[str, Any]:
        rule = validation.alert_rule(body)
        recipients = [address.strip().casefold() for address in rule["notify"]]
        if len(recipients) > 1 or len(set(recipients)) != len(recipients):
            raise validation.Invalid("notify admite como máximo un correo único.")
        if self._alert_email is not None:
            configured = self._alert_email.strip().casefold()
            if recipients and (not configured or recipients[0] != configured):
                raise validation.Invalid("notify debe coincidir con el correo configurado para esta pila.")
        return rule
