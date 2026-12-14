"""Mocked tests for safe, bounded incident simulation."""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from backend.functions.chaos.simulator import (
    COOLDOWN_SECONDS,
    ERROR_INVOCATIONS,
    LATENCY_SECONDS,
    ControlledSimulationError,
    DynamoSimulationCooldown,
    InvalidSimulation,
    SimulationConfigurationError,
    SimulationCoolingDown,
    SimulationStartError,
    UnsupportedSimulation,
    probe_handler,
    start_simulation,
)


CALLER_ARN = "arn:aws:lambda:us-east-2:123456789012:function:claudios-demo-api"
PROBE_ARN = "arn:aws:lambda:us-east-2:123456789012:function:claudios-demo-chaos"
NOW = datetime(2026, 12, 13, 20, 0, tzinfo=timezone.utc)


class FakeCooldown:
    def __init__(self, error: Exception | None = None) -> None:
        self.scenarios: list[str] = []
        self.released: list[str] = []
        self.error = error

    def acquire(self, scenario: str) -> str:
        self.scenarios.append(scenario)
        if self.error:
            raise self.error
        return "lease-token"

    def release(self, token: str) -> None:
        self.released.append(token)


class FakeStreamingBody:
    def __init__(self, body: bytes = b"", error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.closed = False
        self.reads = 0

    def read(self) -> bytes:
        self.reads += 1
        if self.error:
            raise self.error
        return self.body

    def close(self) -> None:
        self.closed = True


class SimulatorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = Mock()
        self.client.invoke.return_value = self.controlled_error_response()
        self.cooldown = FakeCooldown()

    @staticmethod
    def controlled_error_response(payload: object | None = None) -> dict[str, object]:
        error_payload = json.dumps(
            {
                "errorType": "ControlledSimulationError",
                "errorMessage": "Error controlado del simulador Claudios.",
            }
        ).encode()
        return {
            "StatusCode": 200,
            "FunctionError": "Unhandled",
            "Payload": error_payload if payload is None else payload,
        }

    def start(self, scenario: str = "lambda-errors", **kwargs: object) -> dict[str, str]:
        options = {
            "lambda_client": self.client,
            "probe_function_arn": PROBE_ARN,
            "caller_function_arn": CALLER_ARN,
            "cooldown": self.cooldown,
            "clock": lambda: NOW,
        }
        options.update(kwargs)
        return start_simulation(scenario, **options)  # type: ignore[arg-type]

    def test_error_simulation_runs_six_fixed_probes_without_async_retries(self) -> None:
        result = self.start()
        self.assertEqual(result, {"scenario": "lambda-errors", "startedAt": "2026-12-13T20:00:00Z"})
        self.assertEqual(self.client.invoke.call_count, ERROR_INVOCATIONS)
        self.assertEqual(self.cooldown.scenarios, ["lambda-errors"])
        for sequence, call in enumerate(self.client.invoke.call_args_list, start=1):
            self.assertEqual(call.kwargs["FunctionName"], PROBE_ARN)
            self.assertEqual(call.kwargs["InvocationType"], "RequestResponse")
            self.assertEqual(json.loads(call.kwargs["Payload"]), {"scenario": "lambda-errors", "sequence": sequence})
            self.assertNotIn("account", json.loads(call.kwargs["Payload"]))
            self.assertNotIn("functionArn", json.loads(call.kwargs["Payload"]))

    def test_error_simulation_reads_and_closes_boto_stream_payloads(self) -> None:
        bodies: list[FakeStreamingBody] = []

        def invoke(**_: object) -> dict[str, object]:
            body = FakeStreamingBody(
                json.dumps(
                    {
                        "errorType": "ControlledSimulationError",
                        "errorMessage": "Error controlado del simulador Claudios.",
                    }
                ).encode()
            )
            bodies.append(body)
            return self.controlled_error_response(body)

        self.client.invoke.side_effect = invoke
        self.start()
        self.assertEqual(len(bodies), ERROR_INVOCATIONS)
        self.assertTrue(all(body.closed and body.reads == 1 for body in bodies))

    def test_stream_read_error_is_sanitized_and_marks_possible_effects(self) -> None:
        body = FakeStreamingBody(error=OSError("sensitive stream detail"))
        self.client.invoke.return_value = self.controlled_error_response(body)
        with self.assertRaises(SimulationStartError) as caught:
            self.start()
        self.assertEqual(caught.exception.attempted, 1)
        self.assertTrue(caught.exception.effects_possible)
        self.assertEqual(caught.exception.reason, "unexpected_probe_result")
        self.assertNotIn("sensitive stream detail", str(caught.exception))
        self.assertTrue(body.closed)

    def test_latency_scenario_uses_one_invocation(self) -> None:
        body = FakeStreamingBody(b"{}")
        self.client.invoke.return_value = {"StatusCode": 200, "Payload": body}
        self.assertEqual(self.start("lambda-latency")["scenario"], "lambda-latency")
        self.assertEqual(self.client.invoke.call_count, 1)
        self.assertEqual(self.client.invoke.call_args.kwargs["InvocationType"], "RequestResponse")
        self.assertTrue(body.closed)

    def test_latency_probe_failure_is_not_reported_as_started(self) -> None:
        self.client.invoke.return_value = {
            "StatusCode": 200,
            "FunctionError": "Unhandled",
            "Payload": b"{}",
        }
        with self.assertRaises(SimulationStartError) as caught:
            self.start("lambda-latency")
        self.assertEqual(caught.exception.accepted, 0)
        self.assertEqual(caught.exception.attempted, 1)
        self.assertTrue(caught.exception.effects_possible)
        self.assertEqual(caught.exception.reason, "unexpected_probe_result")

    def test_error_probe_must_return_a_lambda_function_error(self) -> None:
        self.client.invoke.return_value = {"StatusCode": 200}
        with self.assertRaises(SimulationStartError) as caught:
            self.start()
        self.assertEqual(caught.exception.accepted, 0)
        self.assertEqual(caught.exception.reason, "unexpected_probe_result")

    def test_error_probe_must_match_the_static_controlled_failure(self) -> None:
        self.client.invoke.return_value = {
            "StatusCode": 200,
            "FunctionError": "Unhandled",
            "Payload": json.dumps({"errorType": "RuntimeError", "errorMessage": "unexpected"}).encode(),
        }
        with self.assertRaises(SimulationStartError) as caught:
            self.start()
        self.assertEqual(caught.exception.accepted, 0)
        self.assertEqual(caught.exception.reason, "unexpected_probe_result")

    def test_cost_spike_is_rejected_without_lock_or_aws_call(self) -> None:
        with self.assertRaises(UnsupportedSimulation):
            self.start("cost-spike")
        self.cooldown.scenarios.clear()
        self.client.invoke.assert_not_called()
        self.assertEqual(self.cooldown.scenarios, [])

    def test_unknown_scenario_is_rejected_before_side_effects(self) -> None:
        with self.assertRaises(InvalidSimulation):
            self.start("lambda-anything")
        self.client.invoke.assert_not_called()
        self.assertEqual(self.cooldown.scenarios, [])

    def test_rejects_cross_account_probe_before_side_effects(self) -> None:
        foreign_account_arn = "arn:aws:lambda:us-east-2:999999999999:function:other"
        with self.assertRaises(SimulationConfigurationError):
            self.start(probe_function_arn=foreign_account_arn)
        self.client.invoke.assert_not_called()
        self.assertEqual(self.cooldown.scenarios, [])

    def test_rejects_cross_region_probe_before_side_effects(self) -> None:
        foreign_region_arn = "arn:aws:lambda:us-east-1:123456789012:function:claudios-demo-chaos"
        with self.assertRaises(SimulationConfigurationError):
            self.start(probe_function_arn=foreign_region_arn)
        self.client.invoke.assert_not_called()
        self.assertEqual(self.cooldown.scenarios, [])

    def test_rejects_another_function_in_the_same_account(self) -> None:
        other_function_arn = "arn:aws:lambda:us-east-2:123456789012:function:other"
        with self.assertRaises(SimulationConfigurationError):
            self.start(probe_function_arn=other_function_arn)
        self.client.invoke.assert_not_called()
        self.assertEqual(self.cooldown.scenarios, [])

    def test_probe_name_is_derived_from_each_stack_api_function_name(self) -> None:
        self.start(
            caller_function_arn="arn:aws:lambda:us-east-2:123456789012:function:preview-api",
            probe_function_arn="arn:aws:lambda:us-east-2:123456789012:function:preview-chaos",
        )
        self.assertEqual(self.client.invoke.call_count, ERROR_INVOCATIONS)

    def test_rejects_qualified_or_invalid_target_arn(self) -> None:
        with self.assertRaises(SimulationConfigurationError):
            self.start(probe_function_arn=f"{PROBE_ARN}:$LATEST")
        self.client.invoke.assert_not_called()

    def test_cooldown_failure_prevents_probe_invocation(self) -> None:
        cooldown = FakeCooldown(SimulationCoolingDown("busy"))
        with self.assertRaises(SimulationCoolingDown):
            self.start(cooldown=cooldown)
        self.client.invoke.assert_not_called()

    def test_dispatch_errors_are_sanitized_and_report_partial_acceptance(self) -> None:
        self.client.invoke.side_effect = [
            self.controlled_error_response(),
            RuntimeError("arn:aws:iam::999999999999:role/private"),
        ]
        with self.assertRaises(SimulationStartError) as caught:
            self.start()
        self.assertEqual(caught.exception.accepted, 1)
        self.assertEqual(caught.exception.attempted, 2)
        self.assertTrue(caught.exception.effects_possible)
        self.assertTrue(caught.exception.partial)
        self.assertEqual(caught.exception.reason, "provider_error")
        self.assertNotIn("999999999999", str(caught.exception))

    def test_definitive_invoke_rejection_does_not_claim_effects_and_releases_cooldown(self) -> None:
        class AccessDenied(Exception):
            response = {"Error": {"Code": "AccessDeniedException", "Message": "private details"}}

        self.client.invoke.side_effect = AccessDenied("private details")
        with self.assertRaises(SimulationStartError) as caught:
            self.start()

        self.assertEqual(caught.exception.accepted, 0)
        self.assertEqual(caught.exception.attempted, 1)
        self.assertFalse(caught.exception.effects_possible)
        self.assertFalse(caught.exception.partial)
        self.assertEqual(caught.exception.reason, "AccessDeniedException")
        self.assertEqual(self.cooldown.released, ["lease-token"])
        self.assertNotIn("private details", str(caught.exception))

    def test_cooldown_stores_a_five_minute_workspace_lock(self) -> None:
        dynamodb = Mock()
        cooldown = DynamoSimulationCooldown(dynamodb, "app-table", "demo", clock=lambda: NOW)
        cooldown.acquire("lambda-errors")
        call = dynamodb.put_item.call_args.kwargs
        self.assertEqual(call["TableName"], "app-table")
        self.assertEqual(call["Item"]["pk"], {"S": "ws#demo"})
        self.assertEqual(call["Item"]["sk"], {"S": "simulation#cooldown"})
        self.assertTrue(call["Item"]["leaseToken"]["S"])
        self.assertEqual(int(call["Item"]["ttl"]["N"]), int(NOW.timestamp()) + COOLDOWN_SECONDS)
        self.assertEqual(call["ConditionExpression"], "attribute_not_exists(pk) OR #ttl <= :now")

    def test_cooldown_release_only_deletes_the_owned_lease(self) -> None:
        dynamodb = Mock()
        cooldown = DynamoSimulationCooldown(dynamodb, "app-table", "demo", clock=lambda: NOW)
        cooldown.release("lease-token")
        call = dynamodb.delete_item.call_args.kwargs
        self.assertEqual(call["ConditionExpression"], "leaseToken = :token")
        self.assertEqual(call["ExpressionAttributeValues"][":token"], {"S": "lease-token"})

    def test_dynamodb_conditional_write_becomes_cooldown_error(self) -> None:
        dynamodb = Mock()
        dynamodb.put_item.side_effect = type(
            "ConditionalFailure",
            (Exception,),
            {"response": {"Error": {"Code": "ConditionalCheckFailedException"}}},
        )()
        cooldown = DynamoSimulationCooldown(dynamodb, "app-table", "demo", clock=lambda: NOW)
        with self.assertRaises(SimulationCoolingDown):
            cooldown.acquire("lambda-errors")

    def test_dynamodb_errors_do_not_leak_provider_details(self) -> None:
        dynamodb = Mock()
        dynamodb.put_item.side_effect = RuntimeError("sensitive backend detail")
        cooldown = DynamoSimulationCooldown(dynamodb, "app-table", "demo", clock=lambda: NOW)
        with self.assertRaises(SimulationStartError) as caught:
            cooldown.acquire("lambda-errors")
        self.assertNotIn("sensitive backend detail", str(caught.exception))
        self.assertEqual(caught.exception.accepted, 0)
        self.assertEqual(caught.exception.reason, "provider_error")

    def test_dynamodb_access_denied_keeps_only_allowlisted_code(self) -> None:
        class AccessDenied(Exception):
            response = {"Error": {"Code": "AccessDeniedException", "Message": "private detail"}}

        dynamodb = Mock()
        dynamodb.put_item.side_effect = AccessDenied("private detail")
        cooldown = DynamoSimulationCooldown(dynamodb, "app-table", "demo", clock=lambda: NOW)
        with self.assertRaises(SimulationStartError) as caught:
            cooldown.acquire("lambda-errors")
        self.assertEqual(caught.exception.reason, "AccessDeniedException")
        self.assertNotIn("private detail", str(caught.exception))

    def test_probe_emits_a_static_controlled_error(self) -> None:
        with self.assertRaises(ControlledSimulationError) as caught:
            probe_handler({"scenario": "lambda-errors", "sequence": 1}, None, sleep=lambda _: None)
        self.assertEqual(str(caught.exception), "Error controlado del simulador Claudios.")

    def test_probe_latency_is_fixed_and_bounded(self) -> None:
        durations: list[float] = []
        result = probe_handler(
            {"scenario": "lambda-latency", "sequence": 1}, None, sleep=durations.append
        )
        self.assertEqual(durations, [LATENCY_SECONDS])
        self.assertEqual(result, {"scenario": "lambda-latency", "completed": True})

    def test_probe_rejects_arbitrary_payload_fields(self) -> None:
        with self.assertNoLogs("backend.functions.chaos.simulator", level="DEBUG"):
            with self.assertRaises(InvalidSimulation):
                probe_handler(
                    {"scenario": "lambda-errors", "sequence": 1, "functionArn": PROBE_ARN,
                     "apiKey": "secret-request-value"},
                    None,
                    sleep=lambda _: None,
                )


if __name__ == "__main__":
    unittest.main()
