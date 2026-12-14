from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

from backend.functions.alerts.notifications import dispatch_notifications


AT = datetime(2026, 12, 13, 20, 0, tzinfo=timezone.utc)
EMAIL = "team@example.com"


def entry(origin="real", notify=None):
    return {"scope": "team", "sk": "alert-outbox#event", "payload": {
        "origin": origin, "notify": [EMAIL] if notify is None else notify,
        "event": {"id": "event-1", "ruleId": "rule-1", "state": "firing",
                  "value": 6, "threshold": 5, "at": "2026-12-13T20:00:00Z",
                  "message": "Errors exceeded the threshold."},
    }}


class Store:
    def __init__(self, items):
        self.items = items
        self.claimed = []
        self.completed = []
        self.retried = []
        self.attempts = 1
        self.retry_delay = 60

    def pending_notifications_for(self, scope, *, now_epoch, limit=25):
        return self.items[:limit]

    def claim_notification(self, scope, sk, *, now_epoch, lease_seconds=120):
        claim = {"scope": scope, "sk": sk, "token": "lease-token", "payload": next(
            item["payload"] for item in self.items if item["sk"] == sk), "attempts": self.attempts}
        self.claimed.append(claim)
        return claim

    def mark_notification(self, claim, *, status, now_epoch):
        self.completed.append((claim["sk"], status))

    def retry_notification(self, claim, *, now_epoch, error_code):
        self.retried.append((claim["sk"], error_code))
        return self.retry_delay


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.sns = Mock()
        self.sns.list_subscriptions_by_topic.return_value = {"Subscriptions": [
            {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "arn:confirmed"},
        ]}
        self.sns.publish.return_value = {"MessageId": "message-1"}

    def test_confirmed_rule_recipient_receives_one_clear_email(self):
        store = Store([entry()])
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic",
                                       at=AT)
        self.assertEqual(result, {"sent": 1, "suppressed": 0, "deferred": 0, "failed": 0})
        self.assertEqual(self.sns.publish.call_count, 1)
        message = self.sns.publish.call_args.kwargs
        self.assertEqual(message["Subject"], "Claudios: alerta activa")
        self.assertIn("Errors exceeded", message["Message"])
        self.assertEqual(store.completed, [("alert-outbox#event", "sent")])

    def test_pending_email_confirmation_is_deferred_without_publish(self):
        store = Store([entry()])
        self.sns.list_subscriptions_by_topic.return_value = {"Subscriptions": [
            {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "PendingConfirmation"},
        ]}
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic",
                                       at=AT)
        self.assertEqual(result["deferred"], 1)
        self.sns.publish.assert_not_called()
        self.assertEqual(store.retried[0][1], "recipient_unconfirmed")

    def test_demo_data_and_unconfigured_recipients_are_suppressed(self):
        other = entry(origin="real", notify=["other@example.com"])
        other["sk"] = "alert-outbox#other"
        store = Store([entry(origin="demo"), other])
        with self.assertLogs("backend.functions.alerts.notifications", level="INFO"):
            result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic",
                                            at=AT)
        self.assertEqual(result["suppressed"], 1)
        self.assertEqual(result["deferred"], 1)
        self.sns.publish.assert_not_called()
        self.assertEqual(store.completed, [("alert-outbox#event", "suppressed")])
        self.assertEqual(store.retried, [("alert-outbox#other", "recipient_mismatch")])

    def test_empty_notify_is_suppressed_without_subscription_checks_or_retries(self):
        store = Store([entry(origin="real", notify=[])])
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["suppressed"], 1)
        self.assertEqual(result["deferred"], 0)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(store.completed, [("alert-outbox#event", "suppressed")])
        self.assertEqual(store.retried, [])
        self.sns.list_subscriptions_by_topic.assert_not_called()
        self.sns.publish.assert_not_called()

    def test_sns_failure_is_recorded_and_retryable(self):
        store = Store([entry()])
        error = RuntimeError("private recipient must not be logged")
        self.sns.publish.side_effect = error
        with self.assertLogs("backend.functions.alerts.notifications", level="ERROR") as logs:
            result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic",
                                            at=AT)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(store.retried[0][1], "publish_failed")
        self.assertNotIn(EMAIL, "\n".join(logs.output))
        self.assertNotIn(str(error), "\n".join(logs.output))

    def test_exhausted_sns_attempt_is_marked_terminal(self):
        store = Store([entry()])
        store.attempts = 8
        store.retry_delay = 0
        self.sns.publish.side_effect = RuntimeError("transient failure")
        with self.assertLogs("backend.functions.alerts.notifications", level="ERROR") as logs:
            result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["failed"], 1)
        self.assertTrue(logs.records[-1].terminal)

    def test_exhausted_unconfirmed_recipient_is_failed_not_deferred(self):
        store = Store([entry()])
        store.attempts = 8
        store.retry_delay = 0
        self.sns.list_subscriptions_by_topic.return_value = {"Subscriptions": [
            {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "PendingConfirmation"},
        ]}
        with self.assertLogs("backend.functions.alerts.notifications", level="WARNING") as logs:
            result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["deferred"], 0)
        self.assertTrue(logs.records[-1].terminal)
        self.sns.publish.assert_not_called()

    def test_malformed_outbox_payload_is_retried_instead_of_dropped(self):
        store = Store([{"scope": "team", "sk": "alert-outbox#broken", "payload": None}])
        with self.assertLogs("backend.functions.alerts.notifications", level="ERROR"):
            result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(store.retried, [("alert-outbox#broken", "invalid_outbox")])

    def test_invalid_clock_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            dispatch_notifications(Store([]), self.sns, scope="team", topic_arn="topic",
                                   at=datetime(2026, 12, 13))

    def test_extra_topic_recipient_prevents_cross_rule_fanout(self):
        self.sns.list_subscriptions_by_topic.return_value = {"Subscriptions": [
            {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "arn:confirmed"},
            {"Protocol": "email", "Endpoint": "other@example.com", "SubscriptionArn": "arn:other"},
        ]}
        store = Store([entry()])
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(store.retried[0][1], "recipient_mismatch")
        self.sns.publish.assert_not_called()

    def test_extra_recipient_on_later_page_prevents_cross_rule_fanout(self):
        self.sns.list_subscriptions_by_topic.side_effect = [
            {"Subscriptions": [
                {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "arn:confirmed"},
            ], "NextToken": "next-page"},
            {"Subscriptions": [
                {"Protocol": "email", "Endpoint": "other@example.com", "SubscriptionArn": "arn:other"},
            ]},
        ]
        store = Store([entry()])
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(self.sns.list_subscriptions_by_topic.call_count, 2)
        self.assertEqual(store.retried[0][1], "recipient_mismatch")
        self.sns.publish.assert_not_called()

    def test_repeated_subscription_token_fails_closed_and_retries(self):
        self.sns.list_subscriptions_by_topic.side_effect = [
            {"Subscriptions": [
                {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "arn:confirmed"},
            ], "NextToken": "same-token"},
            {"Subscriptions": [
                {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "arn:confirmed"},
            ], "NextToken": "same-token"},
        ]
        store = Store([entry()])
        result = dispatch_notifications(store, self.sns, scope="team", topic_arn="topic", at=AT)
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(self.sns.list_subscriptions_by_topic.call_count, 2)
        self.assertEqual(store.retried[0][1], "recipient_unverifiable")
        self.sns.publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
