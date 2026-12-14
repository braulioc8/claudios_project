"""Start tightly bounded simulations against a Lambda in the same AWS stack.

The API integration supplies the target ARN from trusted stack configuration. The
request contributes only a scenario; it can never select an account or resource.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any


ERROR_INVOCATIONS = 6
LATENCY_SECONDS = 5
COOLDOWN_SECONDS = 300
API_FUNCTION_SUFFIX = "-api"
PROBE_FUNCTION_SUFFIX = "-chaos"
SUPPORTED_SCENARIOS = frozenset({"lambda-errors", "lambda-latency"})
SAFE_PROVIDER_CODES = frozenset(
    {
        "AccessDenied",
        "AccessDeniedException",
        "InternalServerError",
        "InvalidParameterValueException",
        "ProvisionedThroughputExceededException",
        "RequestLimitExceeded",
        "ResourceNotFoundException",
        "ServiceException",
        "ServiceUnavailableException",
        "ThrottlingException",
        "TooManyRequestsException",
        "ValidationException",
    }
)
DEFINITE_INVOKE_REJECTIONS = frozenset({
    "AccessDenied", "AccessDeniedException", "InvalidParameterValueException",
    "ResourceNotFoundException", "ThrottlingException", "TooManyRequestsException", "ValidationException",
})


class SimulationConfigurationError(RuntimeError):
    """The simulator is not configured to target its own stack safely."""


class SimulationCoolingDown(RuntimeError):
    """A recent simulation already holds the workspace cooldown."""


class SimulationStartError(RuntimeError):
    """The simulator could not complete every fixed probe invocation."""

    def __init__(self, accepted: int, reason: str = "provider_error", attempted: int = 0,
                 effects_possible: bool | None = None) -> None:
        self.accepted = accepted
        self.attempted = attempted
        self.effects_possible = (accepted > 0 or attempted > 0) if effects_possible is None else effects_possible
        self.partial = self.effects_possible
        self.reason = reason if reason in SAFE_PROVIDER_CODES or reason in {
            "provider_error",
            "unexpected_status",
            "unexpected_probe_result",
        } else "provider_error"
        message = (
            "La simulación pudo producir un incidente; verifica el resultado antes de reintentar."
            if self.effects_possible
            else "No fue posible iniciar la simulación."
        )
        super().__init__(message)


class UnsupportedSimulation(ValueError):
    """The requested scenario has no safe implementation yet."""


class InvalidSimulation(ValueError):
    """The request does not contain a supported simulation scenario."""


class ControlledSimulationError(RuntimeError):
    """Expected failure emitted by the demo probe to create Lambda Errors."""


CONTROLLED_ERROR_MESSAGE = "Error controlado del simulador Claudios."


def _lambda_identity(arn: str | None, *, allow_qualifier: bool) -> tuple[str, str, str, str]:
    if not isinstance(arn, str):
        raise SimulationConfigurationError("El simulador no está configurado correctamente.")
    parts = arn.split(":", 5)
    if len(parts) != 6:
        raise SimulationConfigurationError("El simulador no está configurado correctamente.")
    prefix, partition, service, region, account, resource = parts
    if (
        prefix != "arn"
        or not re.fullmatch(r"aws(?:-[a-z0-9-]+)?", partition)
        or service != "lambda"
        or not region
        or not re.fullmatch(r"[0-9]{12}", account)
        or not resource.startswith("function:")
    ):
        raise SimulationConfigurationError("El simulador no está configurado correctamente.")
    function_name = resource.removeprefix("function:")
    name, separator, qualifier = function_name.partition(":")
    if not name or "*" in name or (separator and (not allow_qualifier or not qualifier)):
        raise SimulationConfigurationError("El simulador no está configurado correctamente.")
    return partition, region, account, name


def _scenario_count(scenario: str) -> int:
    if scenario == "cost-spike":
        raise UnsupportedSimulation("La simulación de costos no está disponible sin cargos reales.")
    if scenario == "lambda-errors":
        return ERROR_INVOCATIONS
    if scenario == "lambda-latency":
        return 1
    raise InvalidSimulation("El escenario de simulación no es válido.")


def validate_scenario(scenario: Any) -> str:
    """Validate the public request value before checking deployment configuration."""
    if not isinstance(scenario, str):
        raise InvalidSimulation("El escenario de simulación no es válido.")
    _scenario_count(scenario)
    return scenario


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise SimulationConfigurationError("El reloj de la simulación debe tener zona horaria.")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _provider_code(error: Exception) -> str | None:
    response = getattr(error, "response", None)
    if not isinstance(response, Mapping):
        return None
    detail = response.get("Error")
    if not isinstance(detail, Mapping):
        return None
    code = detail.get("Code")
    return code if isinstance(code, str) else None


def _safe_provider_code(error: Exception) -> str:
    code = _provider_code(error)
    return code if code in SAFE_PROVIDER_CODES else "provider_error"


def _close_payload(payload: Any) -> None:
    close = getattr(payload, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _is_expected_probe_error(response: Mapping[str, Any]) -> bool:
    if response.get("FunctionError") != "Unhandled":
        _close_payload(response.get("Payload"))
        return False
    payload = response.get("Payload")
    try:
        raw = payload.read() if hasattr(payload, "read") else payload
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if not isinstance(raw, str):
            return False
        error = json.loads(raw)
    except Exception:
        return False
    finally:
        _close_payload(payload)
    return (
        isinstance(error, Mapping)
        and error.get("errorType") == ControlledSimulationError.__name__
        and error.get("errorMessage") == CONTROLLED_ERROR_MESSAGE
    )


class DynamoSimulationCooldown:
    """Acquire a per-workspace cooldown using the existing app table and TTL."""

    def __init__(
        self,
        dynamodb: Any,
        table_name: str,
        workspace: str,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if not table_name or not workspace:
            raise SimulationConfigurationError("El simulador no está configurado correctamente.")
        self._dynamodb = dynamodb
        self._table_name = table_name
        self._workspace = workspace
        self._clock = clock

    def acquire(self, scenario: str) -> str:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise SimulationConfigurationError("El reloj de la simulación debe tener zona horaria.")
        now_seconds = int(now.timestamp())
        token = uuid.uuid4().hex
        item = {
            "pk": {"S": f"ws#{self._workspace}"},
            "sk": {"S": "simulation#cooldown"},
            "ttl": {"N": str(now_seconds + COOLDOWN_SECONDS)},
            "scenario": {"S": scenario},
            "leaseToken": {"S": token},
        }
        try:
            self._dynamodb.put_item(
                TableName=self._table_name,
                Item=item,
                ConditionExpression="attribute_not_exists(pk) OR #ttl <= :now",
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={":now": {"N": str(now_seconds)}},
            )
            return token
        except Exception as error:
            code = _provider_code(error)
            if code == "ConditionalCheckFailedException":
                raise SimulationCoolingDown("Espera unos minutos antes de iniciar otra simulación.") from None
            raise SimulationStartError(accepted=0, reason=_safe_provider_code(error)) from None

    def release(self, token: str) -> None:
        try:
            self._dynamodb.delete_item(
                TableName=self._table_name,
                Key={"pk": {"S": f"ws#{self._workspace}"}, "sk": {"S": "simulation#cooldown"}},
                ConditionExpression="leaseToken = :token",
                ExpressionAttributeValues={":token": {"S": token}},
            )
        except Exception as error:
            if _provider_code(error) != "ConditionalCheckFailedException":
                raise RuntimeError("simulation cooldown release failed") from None


def start_simulation(
    scenario: str,
    *,
    lambda_client: Any,
    probe_function_arn: str,
    caller_function_arn: str | None,
    cooldown: DynamoSimulationCooldown,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, str]:
    """Run the fixed probes and return the contract's `SimulationStarted` shape.

    `probe_function_arn` and `caller_function_arn` must come from trusted runtime
    configuration/context, never from the API request. Invocation is synchronous
    so expected probe errors do not receive Lambda's default async retries.
    """
    count = _scenario_count(scenario)
    caller = _lambda_identity(caller_function_arn, allow_qualifier=True)
    target = _lambda_identity(probe_function_arn, allow_qualifier=False)
    if not caller[3].endswith(API_FUNCTION_SUFFIX):
        raise SimulationConfigurationError("El simulador solo puede usarse desde la Lambda de su propia pila.")
    expected_probe_name = caller[3][:-len(API_FUNCTION_SUFFIX)] + PROBE_FUNCTION_SUFFIX
    if caller[:3] != target[:3] or target[3] != expected_probe_name:
        raise SimulationConfigurationError("El simulador solo puede usar una Lambda de su propia pila.")

    started_at = _iso_utc(clock())
    cooldown_token = cooldown.acquire(scenario)
    accepted = 0
    attempted = 0

    def fail(*, reason: str, effects_possible: bool) -> None:
        if accepted == 0 and not effects_possible:
            try:
                cooldown.release(cooldown_token)
            except Exception:
                # The lease has a short TTL as a fallback if DynamoDB is unavailable.
                pass
        raise SimulationStartError(accepted=accepted, attempted=attempted, reason=reason,
                                   effects_possible=effects_possible)

    for sequence in range(1, count + 1):
        payload = json.dumps({"scenario": scenario, "sequence": sequence}, separators=(",", ":")).encode("utf-8")
        attempted += 1
        try:
            response = lambda_client.invoke(
                FunctionName=probe_function_arn,
                InvocationType="RequestResponse",
                Payload=payload,
            )
        except Exception as error:
            reason = _safe_provider_code(error)
            effects_possible = accepted > 0 or reason not in DEFINITE_INVOKE_REJECTIONS
            fail(reason=reason, effects_possible=effects_possible)
        if not isinstance(response, Mapping):
            fail(reason="unexpected_status", effects_possible=True)
        if response.get("StatusCode") != 200:
            _close_payload(response.get("Payload"))
            fail(reason="unexpected_status", effects_possible=accepted > 0)
        if scenario == "lambda-errors" and not _is_expected_probe_error(response):
            fail(reason="unexpected_probe_result", effects_possible=True)
        if scenario == "lambda-latency":
            _close_payload(response.get("Payload"))
            if response.get("FunctionError"):
                fail(reason="unexpected_probe_result", effects_possible=True)
        accepted += 1

    return {"scenario": scenario, "startedAt": started_at}


def probe_handler(
    event: Mapping[str, Any],
    _context: Any,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run one internal probe; the function must be invokable only by its stack."""
    if not isinstance(event, Mapping) or set(event) != {"scenario", "sequence"}:
        raise InvalidSimulation("La carga interna del simulador no es válida.")
    scenario = event.get("scenario")
    sequence = event.get("sequence")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or not 1 <= sequence <= ERROR_INVOCATIONS:
        raise InvalidSimulation("La carga interna del simulador no es válida.")
    validate_scenario(scenario)
    if scenario == "lambda-errors":
        raise ControlledSimulationError(CONTROLLED_ERROR_MESSAGE)
    if scenario == "lambda-latency":
        sleep(LATENCY_SECONDS)
    return {"scenario": scenario, "completed": True}
