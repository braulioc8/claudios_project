"""Every connected account, whatever its provider: sends each read to the right one and joins the answers."""
from __future__ import annotations

from datetime import date, datetime
import logging
from typing import Any, Callable, Mapping

log = logging.getLogger(__name__)

PREFIXES = {"aws": "AWS/", "supabase": "supabase/", "firebase": "firebase/"}   # how each Service.key starts
_RECONNECT = "El acceso a la cuenta venció o se revocó. Vuelve a conectarla."
_BUSY = "El proveedor está limitando las consultas. Intenta de nuevo en un momento."
_PROBLEMS = {
    "external_id_not_enforced": "El rol no exige el identificador externo. Créalo con el enlace que te damos.",
    "throttled": _BUSY,
    "rate_limited": _BUSY,
    "unauthorized": _RECONNECT,
    "token_expired": _RECONNECT,
    "refresh_failed": _RECONNECT,
    "client_secret_unavailable": "La conexión OAuth no está disponible temporalmente. Intenta de nuevo.",
    "not_configured": "Falta configurar correctamente el secreto OAuth de este proveedor.",
    "forbidden": "La cuenta no nos dio permiso para leer estos datos.",
    "plan_or_scope_restricted": "Supabase no dio acceso: falta el permiso o el plan del proyecto no lo incluye.",
    "insufficient_scope": "Faltó aceptar algún permiso de lectura. Conecta de nuevo y acéptalos todos.",
    "no_projects": "Esa cuenta no tiene proyectos a los que podamos acceder.",
    "several_projects": "Esa cuenta tiene varios proyectos y no sabemos cuál mostrar. Configura cuál en el despliegue.",
    "invalid_state": "El enlace para conectar venció. Empieza de nuevo.",
}


def explain(error: RuntimeError, provider: str = "aws") -> tuple[str, str]:
    """(code, message for the person) of an error raised by any connector."""
    code = getattr(error, "code", "provider_failed")
    if code == "access_denied":
        return code, ("AWS no nos dejó usar el rol. Si lo acabas de crear, espera un minuto y vuelve a intentar."
                      if provider == "aws" else "Cancelaste la autorización. No se conectó nada.")
    return code, _PROBLEMS.get(code, "No pudimos leer la cuenta conectada. Intenta de nuevo.")


class Accounts:
    """`providers` has only the ones that are configured; each reads one connection at a time."""

    def __init__(self, workspace: str, store: Any, providers: Mapping[str, Any]) -> None:
        self._workspace, self._store, self._providers = workspace, store, providers

    # Connecting

    def connections(self) -> list[dict[str, Any]]:
        return self._store.list(self._workspace)

    def can_connect(self, provider: str) -> bool:
        return provider in self._providers and getattr(self._providers[provider], "can_connect", True)

    def has_provider(self, provider: str) -> bool:
        """Whether this deployment has a provider adapter, even if its secret is temporarily unavailable."""
        return provider in self._providers

    def connection_error(self, provider: str) -> RuntimeError | None:
        """Return a provider's last safe configuration error after a failed readiness check."""
        if provider not in self._providers:
            return None
        error = getattr(self._providers[provider], "connection_error", None)
        return error if isinstance(error, RuntimeError) else None

    def start(self, provider: str) -> dict[str, str]:
        return self._providers[provider].start()

    def register_aws(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return self._providers["aws"].register(request)

    def finish(self, provider: str, query: Mapping[str, str]) -> None:
        self._store.save(self._workspace, self._providers[provider].finish(query, self.connections()))

    def remove(self, id_: str) -> bool:
        connection = next((c for c in self.connections() if c["id"] == id_), None)
        if connection is None:
            return False
        if connection["provider"] in self._providers:
            self._providers[connection["provider"]].remove(id_)
        return self._store.delete(self._workspace, id_)

    # Reading

    def _provider(self, name: str) -> Any:
        if name not in self._providers:
            raise RuntimeError(f"{name} is not configured")
        return self._providers[name]

    def _read(self, connection: Mapping[str, Any], method: str, *args: Any, **kwargs: Any) -> Any:
        provider = self._provider(connection["provider"])
        try:
            # One marked with an error is tried again: the connectors only accept `connected`.
            return getattr(provider, method)({**connection, "status": "connected"}, *args, **kwargs)
        except RuntimeError as error:
            if getattr(error, "code", None) in ("unauthorized", "token_expired"):
                provider.reset(connection["id"])
            raise

    def _each(self, connections: list[dict[str, Any]], read: Callable[[dict[str, Any]], list[Any]],
              report: Callable[[dict[str, Any], RuntimeError | None], None] = lambda *_: None) -> list[Any]:
        """One account that fails does not hide the others; if none answers, that is the error."""
        found, failed = [], []
        for connection in connections:
            try:
                items, error = read(connection), None
            except RuntimeError as problem:
                log.warning("connection %s failed: %s", connection["id"], problem)
                items, error = [], problem
                failed.append(problem)
            found += items
            report(connection, error)
        if failed and len(failed) == len(connections):
            raise failed[0]
        return found

    def _mark(self, connection: dict[str, Any], error: RuntimeError | None) -> None:
        """Keep in the connection whether it could be read, so that the dashboard shows the one that is missing."""
        marked = {k: v for k, v in connection.items() if k != "error"}
        marked["status"] = "error" if error else "connected"
        if error:
            marked["error"] = explain(error, connection["provider"])[1]
        if marked != connection:
            self._store.update(self._workspace, marked)

    def services(self, connections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return self._each(connections, lambda c: self._read(c, "services"), self._mark)

    def service_metrics(self, connection: Mapping[str, Any], service_id: str) -> list[dict[str, Any]]:
        return self._read(connection, "service_metrics", service_id)

    def query(self, connections: list[dict[str, Any]], refs: list[dict[str, Any]], start: datetime, end: datetime,
              period: int) -> list[dict[str, Any]]:
        known = {c["id"]: {**c, "status": "connected"} for c in connections}
        if any(ref["connectionId"] not in known for ref in refs):
            raise ValueError("unknown connection")
        owners = [known[ref["connectionId"]]["provider"] for ref in refs]
        series: dict[int, dict[str, Any]] = {}
        for name in set(owners):
            mine = [i for i, owner in enumerate(owners) if owner == name]
            series.update(zip(mine, self._provider(name).query(known, [refs[i] for i in mine], start, end, period)))
        return [series[i] for i in range(len(refs))]

    def costs(self, connections: list[dict[str, Any]], start: date, end: date) -> list[dict[str, Any]]:
        # Not `_each`: a total with a missing account would look like a smaller bill.
        return [item for c in connections for item in self._read(c, "costs", start, end)]

    def logs(self, connections: list[dict[str, Any]], *, service: str | None, level: str | None,
             limit: int) -> list[dict[str, Any]]:
        asked = [c for c in connections if service is None or service.startswith(PREFIXES[c["provider"]])]
        entries = self._each(asked, lambda c: self._read(c, "logs", service=service, level=level, limit=limit))
        return sorted(entries, key=lambda entry: datetime.fromisoformat(entry["at"]), reverse=True)[:limit]
