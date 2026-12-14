import unittest
from unittest.mock import patch

from backend.functions.alerts import handler as scheduled


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.runtime = (object(), object(), object(), object(), object(), "workspace", "topic")

    def test_failed_evaluation_is_reported_after_outbox_dispatch(self):
        with patch.object(scheduled, "_runtime", return_value=self.runtime), \
                patch.object(scheduled, "run_evaluation", side_effect=RuntimeError("private data")), \
                patch.object(scheduled, "dispatch_notifications", return_value={
                    "sent": 0, "suppressed": 0, "deferred": 0, "failed": 0}) as dispatch:
            with self.assertLogs("backend.functions.alerts.handler", level="ERROR") as logs:
                with self.assertRaisesRegex(RuntimeError, "scheduled alert processing failed"):
                    scheduled.handler({"time": "2026-12-13T20:00:00Z"}, None)

        self.assertEqual(dispatch.call_count, 1)
        self.assertNotIn("private data", "\n".join(logs.output))

    def test_success_returns_evaluation_and_dispatch_counts(self):
        with patch.object(scheduled, "_runtime", return_value=self.runtime), \
                patch.object(scheduled, "run_evaluation", return_value=[{"ruleId": "r1"}]) as evaluate, \
                patch.object(scheduled, "dispatch_notifications", return_value={
                    "sent": 1, "suppressed": 0, "deferred": 0, "failed": 0}) as dispatch:
            result = scheduled.handler({"time": "2026-12-13T20:00:00Z"}, None)

        self.assertEqual(result, {"evaluatedRules": 1, "notifications": {
            "sent": 1, "suppressed": 0, "deferred": 0, "failed": 0}})
        self.assertEqual(evaluate.call_args.kwargs["at"], "2026-12-13T20:00:00+00:00")
        self.assertEqual(dispatch.call_args.kwargs["scope"], "workspace")

    def test_failed_sns_delivery_fails_the_invocation(self):
        with patch.object(scheduled, "_runtime", return_value=self.runtime), \
                patch.object(scheduled, "run_evaluation", return_value=[]), \
                patch.object(scheduled, "dispatch_notifications", return_value={
                    "sent": 0, "suppressed": 0, "deferred": 0, "failed": 1}):
            with self.assertLogs("backend.functions.alerts.handler", level="ERROR") as logs:
                with self.assertRaisesRegex(RuntimeError, "scheduled alert processing failed"):
                    scheduled.handler({"time": "2026-12-13T20:00:00Z"}, None)
        self.assertIn("scheduled alert notification delivery failed", "\n".join(logs.output))

    def test_incomplete_dispatch_counts_are_not_reported_as_success(self):
        with patch.object(scheduled, "_runtime", return_value=self.runtime), \
                patch.object(scheduled, "run_evaluation", return_value=[]), \
                patch.object(scheduled, "dispatch_notifications", return_value={"sent": 1}):
            with self.assertLogs("backend.functions.alerts.handler", level="ERROR"):
                with self.assertRaisesRegex(RuntimeError, "scheduled alert processing failed"):
                    scheduled.handler({"time": "2026-12-13T20:00:00Z"}, None)

    def test_invalid_event_time_fails_without_evaluating_at_the_local_clock(self):
        with patch.object(scheduled, "_runtime") as runtime, \
                patch.object(scheduled, "run_evaluation") as evaluate:
            with self.assertLogs("backend.functions.alerts.handler", level="ERROR"):
                with self.assertRaisesRegex(RuntimeError, "scheduled alert event has invalid time"):
                    scheduled.handler({"time": "not-a-time"}, None)
        runtime.assert_not_called()
        evaluate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
