"""Read the connected AWS accounts: gives each connector its clients and joins their answers for the API."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any, Callable, Mapping, Sequence

from backend.connectors.aws import auth, costs, discover, logs, metrics

from .connections import connection_id

log = logging.getLogger(__name__)
Connections = Sequence[Mapping[str, Any]]


class AwsAccounts:
    """`client(service, region, credentials)` builds a boto3 client; without credentials it uses our own role."""

    def __init__(self, *, workspace: str, store: Any, client: Callable[..., Any], cost_cache: costs.CostCache,
                 connect: auth.AwsConnectConfig | None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._workspace, self._store, self._client = workspace, store, client
        self._cost_cache, self._connect, self._clock = cost_cache, connect, clock
        self._credentials: dict[str, Mapping[str, Any]] = {}   # reused while the Lambda stays warm

    # Connecting accounts

    @property
    def can_connect(self) -> bool:
        return self._connect is not None

    def connections(self) -> list[dict[str, Any]]:
        return self._store.list(self._workspace)

    def start(self) -> dict[str, str]:
        assert self._connect is not None
        return auth.start_connect(workspace=self._workspace, config=self._connect, store=self._store)

    def register(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return auth.register_connection(workspace=self._workspace, request=request, store=self._store,
                                        client=self._client("sts"),
                                        connection_id=connection_id(str(request.get("externalId"))))

    def remove(self, id_: str) -> bool:
        self._credentials.pop(id_, None)
        return self._store.delete(self._workspace, id_)

    # Reading them

    def _clients(self, service: str) -> Callable[[Mapping[str, Any], str], Any]:
        return lambda connection, region: self._client(service, region, self._credentials_for(connection["id"]))

    def _credentials_for(self, id_: str) -> Mapping[str, Any]:
        saved = self._credentials.get(id_)
        if saved is None or saved["Expiration"] <= self._clock() + timedelta(minutes=5):
            saved = auth.assume_connected(workspace=self._workspace, connection_id=id_, store=self._store,
                                          client=self._client("sts"))
            self._credentials[id_] = saved
        return saved

    def services(self, connections: Connections) -> list[dict[str, Any]]:
        found = []
        for connection in connections:
            services = discover.discover(connection, client_factory=self._clients("cloudwatch"), now=self._clock())
            spent = self._month_to_date(connection)
            regions = Counter(service["key"] for service in services)
            for service in services:
                # Cost Explorer answers per service, not per region: with several regions the split is unknown.
                if service["key"] in spent and regions[service["key"]] == 1:
                    service["monthToDateCostUsd"] = spent[service["key"]]
            found += services
        return found

    def _month_to_date(self, connection: Mapping[str, Any]) -> dict[str, float]:
        today = self._clock().date()
        try:
            return {item["service"]: item["amountUsd"] for item in self.costs([connection], today.replace(day=1), today)}
        except RuntimeError:   # services are still useful without their cost, e.g. before Cost Explorer is enabled
            log.exception("no costs for connection %s", connection["id"])
            return {}

    def service_metrics(self, connection: Mapping[str, Any], service_id: str) -> list[dict[str, Any]]:
        return metrics.list_service_metrics(connection, service_id, client_factory=self._clients("cloudwatch"))

    def query(self, connections: Connections, refs: list[dict[str, Any]], start: datetime, end: datetime,
              period: int) -> list[dict[str, Any]]:
        return metrics.query(refs, start, end, period, connections={c["id"]: c for c in connections},
                             client_factory=self._clients("cloudwatch"), now=self._clock())

    def costs(self, connections: Connections, start: date, end: date) -> list[dict[str, Any]]:
        return [item for connection in connections
                for item in costs.costs(connection, start, end, client_factory=self._clients("ce"),
                                        cache=self._cost_cache, workspace=self._workspace, now=self._clock())]

    def logs(self, connections: Connections, *, service: str | None, level: str | None,
             limit: int) -> list[dict[str, Any]]:
        entries = [entry for connection in connections
                   for entry in logs.logs(connection, client_factory=self._clients("logs"), service=service,
                                          level=level, limit=limit, now=self._clock())]
        return sorted(entries, key=lambda entry: datetime.fromisoformat(entry["at"]), reverse=True)[:limit]
