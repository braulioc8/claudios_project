"""Connect and read AWS accounts: gives each connector its clients and joins their answers for the API."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any, Callable, Mapping

from backend import catalog
from backend.connectors.aws import auth, costs, discover, health, logs, metrics

from .connections import connection_id

log = logging.getLogger(__name__)

HEALTH_SECONDS = 300   # /services is public and each check asks CloudWatch for metrics, which it charges


class AwsAccounts:
    """`client(service, region, credentials)` builds a boto3 client; without credentials it uses our own role."""

    def __init__(self, *, workspace: str, store: Any, client: Callable[..., Any], cost_cache: costs.CostCache,
                 connect: auth.AwsConnectConfig | None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._workspace, self._store, self._client = workspace, store, client
        self._cost_cache, self._connect, self._clock = cost_cache, connect, clock
        self._credentials: dict[str, Mapping[str, Any]] = {}   # reused while the Lambda stays warm
        self._health: dict[tuple[str, str, str], tuple[datetime, str]] = {}   # same

    # Connecting accounts

    @property
    def can_connect(self) -> bool:
        return self._connect is not None

    def start(self) -> dict[str, str]:
        assert self._connect is not None
        return auth.start_connect(workspace=self._workspace, config=self._connect, store=self._store)

    def register(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return auth.register_connection(workspace=self._workspace, request=request, store=self._store,
                                        client=self._client("sts"),
                                        connection_id=connection_id(str(request.get("externalId"))))

    def reset(self, id_: str) -> None:
        self._credentials.pop(id_, None)

    remove = reset   # the role belongs to the person: they delete its stack

    # Reading them, one connection at a time

    def _clients(self, service: str) -> Callable[[Mapping[str, Any], str], Any]:
        return lambda connection, region: self._client(service, region, self._credentials_for(connection["id"]))

    def _credentials_for(self, id_: str) -> Mapping[str, Any]:
        saved = self._credentials.get(id_)
        if saved is None or saved["Expiration"] <= self._clock() + timedelta(minutes=5):
            saved = auth.assume_connected(workspace=self._workspace, connection_id=id_, store=self._store,
                                          client=self._client("sts"))
            self._credentials[id_] = saved
        return saved

    def services(self, connection: Mapping[str, Any]) -> list[dict[str, Any]]:
        services = discover.discover(connection, client_factory=self._clients("cloudwatch"), now=self._clock(),
                                     check_health=lambda *service: self._check_health(connection, *service))
        spent = self._month_to_date(connection)
        regions = Counter(service["key"] for service in services)
        for service in services:
            # Cost Explorer answers per service, not per region: with several regions the split is unknown.
            if service["key"] in spent and regions[service["key"]] == 1:
                service["monthToDateCostUsd"] = spent[service["key"]]
        return services

    def _check_health(self, connection: Mapping[str, Any], region: str, service: str, observed: Any) -> str:
        key, now = (connection["id"], region, service), self._clock()
        saved = self._health.get(key)
        if saved and saved[0] > now:
            return saved[1]
        try:
            state = health.check(connection, region, service, observed, client_factory=self._clients("cloudwatch"),
                                 catalog=catalog, now=now)
        except RuntimeError:   # the service is still useful without its health
            log.exception("no health for %s", service)
            state = "unknown"
        self._health[key] = now + timedelta(seconds=HEALTH_SECONDS), state
        return state

    def _month_to_date(self, connection: Mapping[str, Any]) -> dict[str, float]:
        today = self._clock().date()
        try:
            return {item["service"]: item["amountUsd"] for item in self.costs(connection, today.replace(day=1), today)}
        except RuntimeError:   # services are still useful without their cost, e.g. before Cost Explorer is enabled
            log.exception("no costs for connection %s", connection["id"])
            return {}

    def service_metrics(self, connection: Mapping[str, Any], service_id: str) -> list[dict[str, Any]]:
        return metrics.list_service_metrics(connection, service_id, client_factory=self._clients("cloudwatch"))

    def query(self, connections: Mapping[str, Mapping[str, Any]], refs: list[dict[str, Any]], start: datetime,
              end: datetime, period: int) -> list[dict[str, Any]]:
        return metrics.query(refs, start, end, period, connections=connections,
                             client_factory=self._clients("cloudwatch"), now=self._clock())

    def costs(self, connection: Mapping[str, Any], start: date, end: date) -> list[dict[str, Any]]:
        return costs.costs(connection, start, end, client_factory=self._clients("ce"), cache=self._cost_cache,
                           workspace=self._workspace, now=self._clock(), include_zero=True)   # $0 is an answer

    def logs(self, connection: Mapping[str, Any], **filters: Any) -> list[dict[str, Any]]:
        return logs.logs(connection, client_factory=self._clients("logs"), now=self._clock(), **filters)
