import hashlib
import json
import unittest
from unittest.mock import Mock

from botocore.exceptions import ClientError

from backend.functions.alerts.dynamo import DynamoAlertStore, DynamoRuleSource
from backend.functions.alerts.integration import RuleSnapshot, StateSnapshot


RULE = {"id": "rule-1", "name": "Errors", "target": {"kind": "metric"},
        "threshold": {"op": "gt", "value": 5, "windowMinutes": 5},
        "notify": ["team@example.com"], "enabled": True}
AT = "2026-12-13T20:00:00Z"
EVENT = {"id": "a" * 64, "ruleId": "rule-1", "state": "firing", "value": 6,
         "threshold": 5, "at": AT, "message": "Rule fired."}


class DynamoRuleSourceTests(unittest.TestCase):
    def test_reads_pages_and_generates_stable_revision_for_compare_and_swap(self):
        raw = json.dumps(RULE, separators=(",", ":"))
        client = Mock()
        client.query.side_effect = [
            {"Items": [{"sk": {"S": "rule#rule-1"}, "payload": {"S": raw}}],
             "LastEvaluatedKey": {"pk": {"S": "ws#team"}, "sk": {"S": "rule#1"}}},
            {"Items": []},
        ]
        source = DynamoRuleSource(client, "app", "team")
        snapshot, = source.list_rules()
        self.assertEqual(snapshot.rule, RULE)
        self.assertEqual(snapshot.scope, "team")
        self.assertEqual(snapshot.revision, hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(snapshot.condition_payload, raw)
        self.assertEqual(client.query.call_count, 2)
        self.assertEqual(client.query.call_args.kwargs["ExclusiveStartKey"]["sk"]["S"], "rule#1")

    def test_invalid_item_fails_closed_without_exposing_payload(self):
        client = Mock()
        client.query.return_value = {"Items": [{"payload": {"S": "not-json"}}]}
        with self.assertRaisesRegex(RuntimeError, "alert rule read failed"):
            DynamoRuleSource(client, "app", "team").list_rules()


class DynamoAlertStoreTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.store = DynamoAlertStore(self.client, "app")
        raw = json.dumps(RULE, separators=(",", ":"))
        self.rule = RuleSnapshot(RULE, hashlib.sha256(raw.encode()).hexdigest(), "team", raw)

    def test_read_state_is_consistent_and_returns_revision_fields(self):
        self.client.get_item.return_value = {"Item": {
            "state": {"S": "firing"}, "revision": {"S": "revision-1"},
            "evaluatedAt": {"S": AT}, "ruleRevision": {"S": "rule-revision"},
        }}
        state = self.store.read_state("team", "rule-1", "real")
        self.assertEqual(state, StateSnapshot("firing", "revision-1", AT, "rule-revision"))
        self.assertTrue(self.client.get_item.call_args.kwargs["ConsistentRead"])

    def test_transition_state_event_and_outbox_are_one_transaction(self):
        self.store.commit_evaluation(rule=self.rule, origin="real",
                                     expected_state=StateSnapshot(None, None, None, None),
                                     assessment={"status": "firing"}, evaluated_at=AT, events=[EVENT])
        call = self.client.transact_write_items.call_args.kwargs
        writes = call["TransactItems"]
        self.assertEqual(len(writes), 4)
        self.assertIn("ConditionCheck", writes[0])
        self.assertEqual(writes[0]["ConditionCheck"]["ConditionExpression"], "#payload = :expected")
        self.assertEqual(writes[1]["Put"]["ConditionExpression"], "attribute_not_exists(#revision)")
        self.assertEqual(writes[2]["Put"]["Item"]["sk"]["S"], f"alert-event#{AT}#{EVENT['id']}")
        outbox = writes[3]["Put"]["Item"]
        self.assertEqual(outbox["status"]["S"], "pending")
        self.assertEqual(json.loads(outbox["payload"]["S"])["notify"], RULE["notify"])
        self.assertEqual(len(call["ClientRequestToken"]), 36)

    def test_rule_and_state_conditions_are_required(self):
        snapshot = RuleSnapshot(RULE, "v1", "team")
        with self.assertRaisesRegex(ValueError, "conditional persisted rule"):
            self.store.commit_evaluation(rule=snapshot, origin="real",
                                         expected_state=StateSnapshot(None, None, None, None),
                                         assessment={"status": "firing"}, evaluated_at=AT, events=[])

    def test_transaction_error_is_sanitized(self):
        self.client.transact_write_items.side_effect = RuntimeError("private recipient or data")
        with self.assertRaisesRegex(RuntimeError, "alert evaluation transaction failed") as caught:
            self.store.commit_evaluation(rule=self.rule, origin="real",
                                         expected_state=StateSnapshot(None, None, None, None),
                                         assessment={"status": "firing"}, evaluated_at=AT, events=[])
        self.assertNotIn("private", str(caught.exception))

    def test_claim_conflict_returns_none_and_retry_uses_backoff(self):
        self.client.update_item.side_effect = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException", "Message": "conflict"}}, "UpdateItem")
        self.assertIsNone(self.store.claim_notification("team", "alert-outbox#x", now_epoch=100))
        claim = {"scope": "team", "sk": "alert-outbox#x", "token": "lease", "attempts": 2}
        self.client.update_item.side_effect = None
        delay = self.store.retry_notification(claim, now_epoch=100, error_code="ThrottlingException")
        self.assertEqual(delay, 120)
        request = self.client.update_item.call_args.kwargs
        self.assertEqual(request["ExpressionAttributeValues"][":next"]["N"], "220")
        self.assertEqual(request["ExpressionAttributeValues"][":error"]["S"], "ThrottlingException")

    def test_malformed_outbox_payload_remains_visible_for_retry(self):
        self.client.query.return_value = {"Items": [
            {"sk": {"S": "alert-outbox#broken"}, "payload": {"S": "not-json"}},
        ]}
        items = self.store.pending_notifications_for("team", now_epoch=100)
        self.assertEqual(items, [{"scope": "team", "sk": "alert-outbox#broken", "payload": None}])

        self.client.update_item.return_value = {"Attributes": {
            "payload": {"S": "not-json"}, "attempts": {"N": "1"},
        }}
        claim = self.store.claim_notification("team", "alert-outbox#broken", now_epoch=100)
        self.assertIsNone(claim["payload"])


if __name__ == "__main__":
    unittest.main()
