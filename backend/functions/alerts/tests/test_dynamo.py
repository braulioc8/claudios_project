import hashlib
import json
from pathlib import Path
import unittest
from datetime import datetime
from unittest.mock import Mock

import boto3
from botocore.exceptions import ClientError
from botocore.stub import Stubber
import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from backend.functions.alerts.dynamo import (
    MAX_NOTIFICATION_ATTEMPTS,
    OUTBOX_DUE_INDEX,
    DynamoAlertStore,
    DynamoRuleSource,
)
from backend.functions.alerts.integration import RuleSnapshot, StateSnapshot


RULE = {"id": "rule-1", "name": "Errors", "target": {"kind": "metric"},
        "threshold": {"op": "gt", "value": 5, "windowMinutes": 5},
        "notify": ["team@example.com"], "enabled": True}
AT = "2026-12-13T20:00:00Z"
EVENT = {"id": "a" * 64, "ruleId": "rule-1", "state": "firing", "value": 6,
         "threshold": 5, "at": AT, "message": "Rule fired."}
ROOT = Path(__file__).resolve().parents[4]


class CloudFormationLoader(yaml.SafeLoader):
    pass


def _intrinsic(loader, suffix, node):
    if isinstance(node, ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, SequenceNode):
        value = loader.construct_sequence(node)
    elif isinstance(node, MappingNode):
        value = loader.construct_mapping(node)
    else:
        raise TypeError(f"unsupported CloudFormation node: {type(node).__name__}")
    return {f"!{suffix}": value}


CloudFormationLoader.add_multi_constructor("!", _intrinsic)


class DynamoInfrastructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = yaml.load((ROOT / "infra" / "template.yaml").read_text(encoding="utf-8"),
                                 Loader=CloudFormationLoader)
        cls.resources = cls.template["Resources"]

    def test_outbox_gsi_schema_matches_query_keys(self):
        table = self.resources["AppTable"]["Properties"]
        index = next(index for index in table["GlobalSecondaryIndexes"]
                     if index["IndexName"] == OUTBOX_DUE_INDEX)
        self.assertEqual(index["KeySchema"], [
            {"AttributeName": "outboxPartition", "KeyType": "HASH"},
            {"AttributeName": "outboxDueAt", "KeyType": "RANGE"},
        ])
        self.assertEqual(index["Projection"], {"ProjectionType": "INCLUDE", "NonKeyAttributes": ["payload"]})

    def test_public_aws_connection_allowlist_is_wired_to_api_lambda(self):
        parameters = self.template["Parameters"]
        self.assertEqual(parameters["PublicAwsConnectionId"]["Default"], "")
        environment = self.resources["ApiFunction"]["Properties"]["Environment"]["Variables"]
        self.assertEqual(environment["PUBLIC_AWS_CONNECTION_ID"], {"!Ref": "PublicAwsConnectionId"})
        self.assertEqual(parameters["PublicConnectionIds"]["Default"], "")
        self.assertEqual(environment["PUBLIC_CONNECTION_IDS"], {"!Ref": "PublicConnectionIds"})

    def test_api_role_has_exact_gsi_query_permission_and_scoped_assume_role(self):
        statements = self.resources["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
        index_query = [statement for statement in statements
                       if statement.get("Action") == "dynamodb:Query"]
        self.assertEqual(len(index_query), 1)
        self.assertEqual(index_query[0]["Resource"], {"!Sub": "${AppTable.Arn}/index/AlertOutboxDueIndex"})

        assume_role = next(statement for statement in statements
                           if "sts:AssumeRole" in statement.get("Action", []))
        self.assertEqual(assume_role["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": [
            {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-api"},
            {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-alert-evaluator"},
        ]}})

    def test_api_and_alert_only_permissions_are_restricted_by_source_function(self):
        statements = self.resources["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
        api_arn = {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-api"}
        evaluator_arn = {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-alert-evaluator"}

        api_only_actions = (
            "dynamodb:DeleteItem",
            "secretsmanager:CreateSecret",
            "secretsmanager:DeleteSecret",
        )
        for action in api_only_actions:
            statement = next(item for item in statements if action in item.get("Action", []))
            self.assertEqual(statement["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": api_arn}})

        shared_actions = {"dynamodb:GetItem", "dynamodb:Query", "dynamodb:PutItem",
                          "dynamodb:UpdateItem", "dynamodb:ConditionCheckItem"}
        shared_table = next(item for item in statements if item.get("Resource") == {"!GetAtt": "AppTable.Arn"}
                            and shared_actions <= set(item.get("Action", [])))
        self.assertEqual(shared_table["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": [api_arn, evaluator_arn]}})
        shared_cache = next(item for item in statements if item.get("Resource") == {"!GetAtt": "CacheTable.Arn"}
                            and item.get("Action") == ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"])
        self.assertEqual(shared_cache["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": [api_arn, evaluator_arn]}})
        outbox_query = next(item for item in statements if item.get("Resource") == {
            "!Sub": "${AppTable.Arn}/index/AlertOutboxDueIndex"})
        self.assertEqual(outbox_query["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": evaluator_arn}})

        secret_read_write = next(
            item for item in statements if "secretsmanager:GetSecretValue" in item.get("Action", [])
        )
        secret_resources = [
            {"!Sub": "arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:claudios/supabase/demo/*"},
            {"!Sub": "arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:claudios/firebase/demo/*"},
        ]
        self.assertEqual(set(secret_read_write["Action"]), {
            "secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue"
        })
        self.assertEqual(secret_read_write["Resource"], secret_resources)
        self.assertEqual(
            secret_read_write["Condition"],
            {"ArnEquals": {"lambda:SourceFunctionArn": [api_arn, evaluator_arn]}},
        )
        secret_lifecycle = next(
            item for item in statements if "secretsmanager:CreateSecret" in item.get("Action", [])
        )
        self.assertEqual(set(secret_lifecycle["Action"]), {
            "secretsmanager:CreateSecret", "secretsmanager:DeleteSecret"
        })
        self.assertEqual(secret_lifecycle["Resource"], secret_resources)

        sns = next(item for item in statements if "sns:Publish" in item.get("Action", []))
        self.assertEqual(sns["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": evaluator_arn}})
        conditional_dlq_permission = next(item for item in statements if "!If" in item)
        condition, dlq, omitted = conditional_dlq_permission["!If"]
        self.assertEqual(condition, "EnableAlertEvaluationSchedule")
        self.assertEqual(dlq["Action"], "sqs:SendMessage")
        self.assertEqual(dlq["Resource"], {"!GetAtt": "AlertEvaluationDeadLetterQueue.Arn"})
        self.assertEqual(dlq["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": evaluator_arn}})
        self.assertEqual(omitted, {"!Ref": "AWS::NoValue"})

    def test_dynamodb_transactions_use_item_level_iam_actions(self):
        statements = self.resources["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
        all_actions = set()
        for item in statements:
            configured = item.get("Action", [])
            all_actions.update(configured if isinstance(configured, list) else [configured])
        app_table = next(item for item in statements if item.get("Resource") == {"!GetAtt": "AppTable.Arn"})
        self.assertNotIn("dynamodb:TransactWriteItems", all_actions)
        self.assertTrue({"dynamodb:ConditionCheckItem", "dynamodb:PutItem", "dynamodb:UpdateItem"}
                        <= set(app_table["Action"]))

    def test_alert_runtime_has_bounded_on_failure_queue_and_sns_alarm(self):
        alert_function = self.resources["AlertEvaluationFunction"]
        self.assertTrue(self.template["Parameters"]["AlertEmail"]["NoEcho"])
        self.assertEqual(self.template["Parameters"]["EnableAlertEvaluation"]["Default"], "false")
        email_rule = self.template["Rules"]["AlertEvaluationRequiresEmail"]
        self.assertEqual(email_rule["RuleCondition"], {"!Equals": [{"!Ref": "EnableAlertEvaluation"}, "true"]})
        self.assertEqual(email_rule["Assertions"][0]["Assert"],
                         {"!Not": [{"!Equals": [{"!Ref": "AlertEmail"}, ""]}]})
        self.assertEqual(alert_function["Condition"], "EnableAlertEvaluationSchedule")
        schedule = alert_function["Properties"]["Events"]["EveryMinute"]
        self.assertEqual(schedule["Properties"]["Schedule"], "rate(1 minute)")
        logging_config = alert_function["Properties"]["LoggingConfig"]
        self.assertEqual(logging_config["LogFormat"], "JSON")
        self.assertEqual(logging_config["ApplicationLogLevel"], "INFO")
        self.assertEqual(logging_config["SystemLogLevel"], "WARN")
        event_config = self.resources["AlertEvaluationEventInvokeConfig"]["Properties"]
        self.assertEqual(event_config["MaximumRetryAttempts"], 2)
        self.assertEqual(event_config["DestinationConfig"]["OnFailure"]["Destination"],
                         {"!GetAtt": "AlertEvaluationDeadLetterQueue.Arn"})
        dead_letter_queue = self.resources["AlertEvaluationDeadLetterQueue"]
        self.assertEqual(dead_letter_queue["Type"], "AWS::SQS::Queue")
        self.assertEqual(dead_letter_queue["Condition"], "EnableAlertEvaluationSchedule")
        statements = self.resources["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
        dead_letter_permissions = [statement for statement in statements
                                   if "!If" in statement and "sqs:SendMessage" in statement["!If"][1].get("Action", [])]
        self.assertEqual(len(dead_letter_permissions), 1)
        self.assertEqual(dead_letter_permissions[0]["!If"][0], "EnableAlertEvaluationSchedule")
        alarm = self.resources["AlertEvaluationErrorAlarm"]["Properties"]
        self.assertEqual(alarm["AlarmActions"], [{"!Ref": "AlertTopic"}])
        self.assertEqual(alarm["Dimensions"][0]["Value"], {"!Ref": "AlertEvaluationFunction"})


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
        rule = {**RULE, "target": {"kind": "metric", "ref": {"connectionId": "aws-1"}}}
        raw = json.dumps(rule, separators=(",", ":"))
        self.rule = RuleSnapshot(rule, hashlib.sha256(raw.encode()).hexdigest(), "team", raw)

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
        persisted_event = json.loads(writes[2]["Put"]["Item"]["payload"]["S"])
        self.assertEqual(persisted_event["notificationStatus"], "pending")
        self.assertEqual(persisted_event["_visibilityConnectionId"], "aws-1")
        outbox = writes[3]["Put"]["Item"]
        self.assertEqual(outbox["status"]["S"], "pending")
        self.assertEqual(outbox["outboxPartition"]["S"], "ws#team#pending")
        expected_due = int(datetime.fromisoformat(AT.replace("Z", "+00:00")).timestamp())
        self.assertEqual(outbox["outboxDueAt"]["N"], str(expected_due))
        outbox_payload = json.loads(outbox["payload"]["S"])
        self.assertEqual(outbox_payload["notify"], RULE["notify"])
        self.assertEqual(outbox_payload["event"]["_visibilityConnectionId"], "aws-1")
        self.assertEqual(len(call["ClientRequestToken"]), 36)

    def test_cost_transition_scopes_event_and_outbox_to_its_connection(self):
        rule = {**RULE, "target": {"kind": "cost", "scope": "month-to-date", "connectionId": "aws-1"}}
        raw = json.dumps(rule, separators=(",", ":"))
        snapshot = RuleSnapshot(rule, hashlib.sha256(raw.encode()).hexdigest(), "team", raw)
        self.store.commit_evaluation(rule=snapshot, origin="real",
                                     expected_state=StateSnapshot(None, None, None, None),
                                     assessment={"status": "firing"}, evaluated_at=AT, events=[EVENT])
        writes = self.client.transact_write_items.call_args.kwargs["TransactItems"]
        persisted = json.loads(writes[2]["Put"]["Item"]["payload"]["S"])
        outbox = json.loads(writes[3]["Put"]["Item"]["payload"]["S"])
        self.assertEqual(persisted["_visibilityConnectionId"], "aws-1")
        self.assertEqual(outbox["event"]["_visibilityConnectionId"], "aws-1")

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
        self.assertEqual(request["ExpressionAttributeValues"][":partition"]["S"], "ws#team#pending")
        self.assertIn("outboxDueAt = :next", request["UpdateExpression"])

    def test_due_outbox_queries_only_pending_and_expired_lease_index_partitions(self):
        client = boto3.client("dynamodb", region_name="us-east-2",
                              aws_access_key_id="testing", aws_secret_access_key="testing")
        store = DynamoAlertStore(client, "app")
        pending = {"pk": {"S": "ws#team"}, "sk": {"S": "alert-outbox#pending"},
                   "outboxPartition": {"S": "ws#team#pending"}, "outboxDueAt": {"N": "80"},
                   "payload": {"S": json.dumps({"origin": "real"})}}
        pending_later = {"pk": {"S": "ws#team"}, "sk": {"S": "alert-outbox#pending-later"},
                         "outboxPartition": {"S": "ws#team#pending"}, "outboxDueAt": {"N": "85"},
                         "payload": {"S": json.dumps({"origin": "estimated"})}}
        sending = {"pk": {"S": "ws#team"}, "sk": {"S": "alert-outbox#expired"},
                   "outboxPartition": {"S": "ws#team#sending"}, "outboxDueAt": {"N": "90"},
                   "payload": {"S": json.dumps({"origin": "real"})}}
        cursor = {key: pending[key] for key in ("pk", "sk", "outboxPartition", "outboxDueAt")}
        expected_base = {
            "TableName": "app",
            "IndexName": OUTBOX_DUE_INDEX,
            "KeyConditionExpression": "outboxPartition = :partition AND outboxDueAt <= :now",
            "ExpressionAttributeValues": {":partition": {"S": "ws#team#pending"}, ":now": {"N": "100"}},
            "ExpressionAttributeNames": {"#pk": "pk", "#sk": "sk"},
            "ProjectionExpression": "#pk, #sk, payload, outboxDueAt",
            "ScanIndexForward": True,
            "Limit": 10,
        }
        with Stubber(client) as stub:
            stub.add_response("query", {"Items": [pending], "LastEvaluatedKey": cursor}, expected_base)
            stub.add_response("query", {"Items": [pending_later]}, {
                **expected_base,
                "ExclusiveStartKey": cursor,
            })
            stub.add_response("query", {"Items": [sending]}, {
                **expected_base,
                "ExpressionAttributeValues": {":partition": {"S": "ws#team#sending"}, ":now": {"N": "100"}},
            })
            items = store.pending_notifications_for("team", now_epoch=100, limit=10)
            stub.assert_no_pending_responses()

        self.assertEqual([item["sk"] for item in items], [
            "alert-outbox#pending", "alert-outbox#pending-later", "alert-outbox#expired",
        ])
        self.assertEqual([item["payload"]["origin"] for item in items], ["real", "estimated", "real"])

    def test_malformed_outbox_payload_remains_visible_for_retry(self):
        self.client.query.side_effect = [
            {"Items": [{"pk": {"S": "ws#team"}, "sk": {"S": "alert-outbox#broken"},
                        "outboxDueAt": {"N": "80"}, "payload": {"S": "not-json"}}]},
            {"Items": []},
        ]
        items = self.store.pending_notifications_for("team", now_epoch=100)
        self.assertEqual(items, [{"scope": "team", "sk": "alert-outbox#broken", "payload": None}])

        self.client.update_item.return_value = {"Attributes": {
            "payload": {"S": "not-json"}, "attempts": {"N": "1"},
        }}
        claim = self.store.claim_notification("team", "alert-outbox#broken", now_epoch=100)
        self.assertIsNone(claim["payload"])

    def test_claim_and_completion_move_or_remove_outbox_index_keys(self):
        payload = json.dumps({"event": EVENT, "notify": RULE["notify"], "origin": "real"})
        self.client.update_item.return_value = {"Attributes": {"payload": {"S": payload},
                                                                "attempts": {"N": "1"}}}
        claim = self.store.claim_notification("team", "alert-outbox#event", now_epoch=100)
        claim_request = self.client.update_item.call_args.kwargs
        self.assertIn("outboxPartition = :partition", claim_request["UpdateExpression"])
        self.assertEqual(claim_request["ExpressionAttributeValues"][":partition"]["S"], "ws#team#sending")
        self.assertEqual(claim_request["ExpressionAttributeValues"][":lease"]["N"], "220")
        self.assertIn("REMOVE nextAttemptAt", claim_request["UpdateExpression"])

        self.store.mark_notification(claim, status="sent", now_epoch=150)
        completion = self.client.transact_write_items.call_args.kwargs["TransactItems"]
        self.assertEqual(completion[0]["Update"]["ExpressionAttributeValues"][":status"]["S"], "sent")
        self.assertEqual(json.loads(completion[1]["Update"]["ExpressionAttributeValues"][":payload"]["S"])
                         ["notificationStatus"], "sent")

        self.store.mark_notification(claim, status="suppressed", now_epoch=160)
        suppressed = self.client.transact_write_items.call_args.kwargs["TransactItems"]
        self.assertEqual(suppressed[0]["Update"]["ExpressionAttributeValues"][":status"]["S"], "suppressed")
        self.assertEqual(json.loads(suppressed[1]["Update"]["ExpressionAttributeValues"][":payload"]["S"])
                         ["notificationStatus"], "suppressed")

    def test_retry_limit_marks_terminal_failure_and_removes_outbox_index(self):
        claim = {"scope": "team", "sk": "alert-outbox#event", "token": "lease",
                 "attempts": MAX_NOTIFICATION_ATTEMPTS,
                 "payload": {"event": EVENT}}
        delay = self.store.retry_notification(claim, now_epoch=100, error_code="publish_failed")
        writes = self.client.transact_write_items.call_args.kwargs["TransactItems"]
        request = writes[0]["Update"]
        self.assertEqual(delay, 0)
        self.assertEqual(request["ExpressionAttributeValues"][":failed"]["S"], "failed")
        self.assertEqual(request["ExpressionAttributeValues"][":error"]["S"], "publish_failed")
        self.assertIn("REMOVE leaseUntil, leaseToken, nextAttemptAt, outboxPartition, outboxDueAt",
                      request["UpdateExpression"])
        self.assertEqual(json.loads(writes[1]["Update"]["ExpressionAttributeValues"][":payload"]["S"])
                         ["notificationStatus"], "failed")


if __name__ == "__main__":
    unittest.main()
