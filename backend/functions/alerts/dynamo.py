"""DynamoDB adapters for scheduled alert evaluation and its durable outbox."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Mapping, Sequence
import uuid

from .integration import RuleSnapshot, StateSnapshot

OUTBOX_DUE_INDEX = "AlertOutboxDueIndex"
MAX_NOTIFICATION_ATTEMPTS = 8


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _workspace_key(workspace: str) -> dict[str, dict[str, str]]:
    if not isinstance(workspace, str) or not workspace or len(workspace) > 128:
        raise ValueError("valid workspace is required")
    return {"pk": {"S": f"ws#{workspace}"}}


def _attr(item: Mapping[str, Any], name: str, kind: str = "S") -> Any:
    return item.get(name, {}).get(kind)


def _outbox_partition(scope: str, status: str) -> str:
    if status not in ("pending", "sending"):
        raise ValueError("invalid outbox index status")
    return f"{_workspace_key(scope)['pk']['S']}#{status}"


class DynamoRuleSource:
    """Read the current persisted rules with revisions suitable for transaction checks."""

    def __init__(self, client: Any, table_name: str, workspace: str) -> None:
        if not table_name:
            raise ValueError("DynamoDB table is required")
        self._client, self._table = client, table_name
        self._workspace = workspace
        self._pk = _workspace_key(workspace)["pk"]

    def list_rules(self) -> Sequence[RuleSnapshot]:
        request: dict[str, Any] = {
            "TableName": self._table,
            "KeyConditionExpression": "pk = :pk AND begins_with(sk, :prefix)",
            "ExpressionAttributeValues": {":pk": self._pk, ":prefix": {"S": "rule#"}},
            "ConsistentRead": True,
        }
        snapshots: list[RuleSnapshot] = []
        try:
            while True:
                response = self._client.query(**request)
                for item in response.get("Items", []):
                    raw = _attr(item, "payload")
                    if not isinstance(raw, str):
                        raise ValueError("invalid stored rule")
                    rule = json.loads(raw)
                    if not isinstance(rule, dict) or not isinstance(rule.get("id"), str) or not rule["id"]:
                        raise ValueError("invalid stored rule")
                    if _attr(item, "sk") != f"rule#{rule['id']}":
                        raise ValueError("rule key does not match its document")
                    revision = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                    snapshots.append(RuleSnapshot(rule, revision, self._workspace, raw))
                if not response.get("LastEvaluatedKey"):
                    return snapshots
                request["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        except Exception:
            # Do not leak item contents, recipient addresses, or provider details into logs.
            raise RuntimeError("alert rule read failed") from None


class DynamoAlertStore:
    """Store alert state, contract events and notification outbox atomically."""

    def __init__(self, client: Any, table_name: str) -> None:
        if not table_name:
            raise ValueError("DynamoDB table is required")
        self._client, self._table = client, table_name

    def _key(self, scope: str, sk: str) -> dict[str, Any]:
        return {**_workspace_key(scope), "sk": {"S": sk}}

    def read_state(self, scope: str, rule_id: str, origin: str) -> StateSnapshot:
        try:
            item = self._client.get_item(
                TableName=self._table,
                Key=self._key(scope, f"alert-state#{rule_id}#{origin}"),
                ConsistentRead=True,
            ).get("Item")
            if not item:
                return StateSnapshot(None, None, None, None)
            return StateSnapshot(
                _attr(item, "state"), _attr(item, "revision"),
                _attr(item, "evaluatedAt"), _attr(item, "ruleRevision"),
            )
        except Exception:
            raise RuntimeError("alert state read failed") from None

    def commit_evaluation(self, *, rule: RuleSnapshot, origin: str,
                          expected_state: StateSnapshot, assessment: Mapping[str, Any],
                          evaluated_at: str, events: Sequence[Mapping[str, Any]]) -> None:
        if rule.condition_payload is None:
            raise ValueError("a conditional persisted rule snapshot is required")
        if origin not in ("real", "estimated", "demo"):
            raise ValueError("invalid alert provenance")
        if len(events) > 1:
            raise ValueError("one rule evaluation may create at most one transition")

        rule_id = str(rule.rule["id"])
        state_sk = f"alert-state#{rule_id}#{origin}"
        revision = hashlib.sha256(
            f"{rule.scope}\0{rule_id}\0{origin}\0{rule.revision}\0{evaluated_at}".encode("utf-8")
        ).hexdigest()
        state = {
            **self._key(rule.scope, state_sk),
            "state": {"S": str(assessment["status"])},
            "revision": {"S": revision},
            "evaluatedAt": {"S": evaluated_at},
            "ruleRevision": {"S": rule.revision},
            "payload": {"S": _json({"state": assessment["status"], "evaluatedAt": evaluated_at,
                                     "ruleRevision": rule.revision})},
        }
        condition = {
            "ConditionCheck": {
                "TableName": self._table,
                "Key": self._key(rule.scope, f"rule#{rule_id}"),
                "ConditionExpression": "#payload = :expected",
                "ExpressionAttributeNames": {"#payload": "payload"},
                "ExpressionAttributeValues": {":expected": {"S": rule.condition_payload}},
            }
        }
        if expected_state.revision is None:
            state_condition = "attribute_not_exists(#revision)"
            state_values = None
        else:
            state_condition = "#revision = :expectedRevision"
            state_values = {":expectedRevision": {"S": expected_state.revision}}
        put_state: dict[str, Any] = {
            "TableName": self._table,
            "Item": state,
            "ConditionExpression": state_condition,
            "ExpressionAttributeNames": {"#revision": "revision"},
        }
        if state_values:
            put_state["ExpressionAttributeValues"] = state_values

        transactions: list[dict[str, Any]] = [condition, {"Put": put_state}]
        now_epoch = int(datetime.fromisoformat(evaluated_at.replace("Z", "+00:00")).timestamp())
        for event in events:
            event_id = event.get("id")
            event_at = event.get("at")
            if not isinstance(event_id, str) or not re.fullmatch(r"[a-f0-9]{64}", event_id):
                raise ValueError("invalid alert event id")
            if not isinstance(event_at, str):
                raise ValueError("invalid alert event time")
            recipients = rule.rule.get("notify", [])
            if not isinstance(recipients, list) or not all(isinstance(value, str) for value in recipients):
                raise ValueError("invalid alert recipients")
            event_sk = f"alert-event#{event_at}#{event_id}"
            outbox_sk = f"alert-outbox#{event_at}#{event_id}"
            target = rule.rule.get("target")
            target = target if isinstance(target, Mapping) else {}
            if target.get("kind") == "metric":
                metric_ref = target.get("ref")
                visibility_connection_id = metric_ref.get("connectionId") if isinstance(metric_ref, Mapping) else None
            elif target.get("kind") == "cost":
                visibility_connection_id = target.get("connectionId")
            else:
                visibility_connection_id = None
            persisted_event = {**dict(event), "_visibilityConnectionId": visibility_connection_id}
            transactions.extend([
                {"Put": {
                    "TableName": self._table,
                    "Item": {**self._key(rule.scope, event_sk),
                             "payload": {"S": _json({**persisted_event, "notificationStatus": "pending"})}},
                    "ConditionExpression": "attribute_not_exists(pk)",
                }},
                {"Put": {
                    "TableName": self._table,
                    "Item": {**self._key(rule.scope, outbox_sk),
                             "payload": {"S": _json({"event": persisted_event, "notify": recipients,
                                                     "origin": origin, "ruleName": rule.rule.get("name", "")})},
                             "status": {"S": "pending"}, "attempts": {"N": "0"},
                             "nextAttemptAt": {"N": str(now_epoch)},
                             "outboxPartition": {"S": _outbox_partition(rule.scope, "pending")},
                             "outboxDueAt": {"N": str(now_epoch)}},
                    "ConditionExpression": "attribute_not_exists(pk)",
                }},
            ])

        token = hashlib.sha256(
            f"{rule.scope}\0{rule_id}\0{origin}\0{rule.revision}\0{evaluated_at}".encode("utf-8")
        ).hexdigest()[:36]
        try:
            self._client.transact_write_items(TransactItems=transactions, ClientRequestToken=token)
        except Exception:
            raise RuntimeError("alert evaluation transaction failed") from None

    def pending_notifications_for(self, scope: str, *, now_epoch: int, limit: int = 25) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer")
        result_limit = int(limit)
        page_limit = min(result_limit, 25)
        ready: list[tuple[int, str, dict[str, Any]]] = []
        try:
            for status in ("pending", "sending"):
                status_items = 0
                request: dict[str, Any] = {
                    "TableName": self._table,
                    "IndexName": OUTBOX_DUE_INDEX,
                    "KeyConditionExpression": "outboxPartition = :partition AND outboxDueAt <= :now",
                    "ExpressionAttributeValues": {
                        ":partition": {"S": _outbox_partition(scope, status)},
                        ":now": {"N": str(now_epoch)},
                    },
                    "ExpressionAttributeNames": {"#pk": "pk", "#sk": "sk"},
                    "ProjectionExpression": "#pk, #sk, payload, outboxDueAt",
                    "ScanIndexForward": True,
                    "Limit": page_limit,
                }
                while status_items < result_limit:
                    response = self._client.query(**request)
                    for item in response.get("Items", []):
                        sk = _attr(item, "sk")
                        due_at = _attr(item, "outboxDueAt", "N")
                        if not isinstance(sk, str) or not isinstance(due_at, str):
                            raise ValueError("invalid outbox index item")
                        try:
                            payload = json.loads(_attr(item, "payload"))
                        except (TypeError, json.JSONDecodeError):
                            # Keep poison records visible so the dispatcher can claim
                            # and retry them with a sanitized error signal.
                            payload = None
                        entry = {"scope": scope, "sk": sk, "payload": payload}
                        ready.append((int(due_at), sk, entry))
                        status_items += 1
                        if status_items >= result_limit:
                            break
                    if status_items >= result_limit or not response.get("LastEvaluatedKey"):
                        break
                    request["ExclusiveStartKey"] = response["LastEvaluatedKey"]
            ready.sort(key=lambda item: (item[0], item[1]))
            return [entry for _, _, entry in ready[:result_limit]]
        except Exception:
            raise RuntimeError("alert outbox read failed") from None

    def claim_notification(self, scope: str, sk: str, *, now_epoch: int,
                           lease_seconds: int = 120) -> dict[str, Any] | None:
        token = uuid.uuid4().hex
        try:
            response = self._client.update_item(
                TableName=self._table,
                Key=self._key(scope, sk),
                UpdateExpression="SET #status = :sending, outboxPartition = :partition, outboxDueAt = :lease, leaseUntil = :lease, leaseToken = :token, attempts = if_not_exists(attempts, :zero) + :one REMOVE nextAttemptAt",
                ConditionExpression="(#status = :pending AND nextAttemptAt <= :now) OR (#status = :sending AND leaseUntil <= :now)",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={":pending": {"S": "pending"}, ":sending": {"S": "sending"},
                                          ":partition": {"S": _outbox_partition(scope, "sending")},
                                          ":now": {"N": str(now_epoch)}, ":lease": {"N": str(now_epoch + lease_seconds)},
                                          ":token": {"S": token}, ":zero": {"N": "0"}, ":one": {"N": "1"}},
                ReturnValues="ALL_NEW",
            )
            item = response.get("Attributes", {})
            try:
                payload = json.loads(_attr(item, "payload"))
            except (TypeError, json.JSONDecodeError):
                payload = None
            return {"scope": scope, "sk": sk, "token": token, "payload": payload,
                    "attempts": int(_attr(item, "attempts", "N") or 0)}
        except Exception as error:
            response = getattr(error, "response", None)
            code = response.get("Error", {}).get("Code") if isinstance(response, Mapping) else None
            if code == "ConditionalCheckFailedException":
                return None
            raise RuntimeError("alert outbox claim failed") from None

    def mark_notification(self, claim: Mapping[str, Any], *, status: str,
                          now_epoch: int) -> None:
        if status not in ("sent", "suppressed"):
            raise ValueError("invalid notification completion status")
        try:
            outbox_update = {"Update": {
                "TableName": self._table,
                "Key": self._key(str(claim["scope"]), str(claim["sk"])),
                "UpdateExpression": "SET #status = :status, completedAt = :now REMOVE leaseUntil, leaseToken, nextAttemptAt, outboxPartition, outboxDueAt",
                "ConditionExpression": "#status = :sending AND leaseToken = :token",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":status": {"S": status}, ":sending": {"S": "sending"},
                                              ":now": {"N": str(now_epoch)}, ":token": {"S": str(claim["token"])}}
            }}
            event_update = self._event_notification_update(claim, status)
            if event_update is None:
                self._client.update_item(**outbox_update["Update"])
            else:
                self._client.transact_write_items(
                    TransactItems=[outbox_update, event_update],
                    ClientRequestToken=str(claim["token"])[:36],
                )
        except Exception:
            raise RuntimeError("alert outbox completion failed") from None

    def _event_notification_update(self, claim: Mapping[str, Any], status: str) -> dict[str, Any] | None:
        payload = claim.get("payload")
        event = payload.get("event") if isinstance(payload, Mapping) else None
        event_id = event.get("id") if isinstance(event, Mapping) else None
        event_at = event.get("at") if isinstance(event, Mapping) else None
        if (not isinstance(event_id, str) or not re.fullmatch(r"[a-f0-9]{64}", event_id)
                or not isinstance(event_at, str)):
            return None
        try:
            datetime.fromisoformat(event_at.replace("Z", "+00:00"))
        except ValueError:
            return None
        event_payload = _json({**dict(event), "notificationStatus": status})
        return {"Update": {
            "TableName": self._table,
            "Key": self._key(str(claim["scope"]), f"alert-event#{event_at}#{event_id}"),
            "UpdateExpression": "SET #payload = :payload",
            "ConditionExpression": "attribute_exists(pk)",
            "ExpressionAttributeNames": {"#payload": "payload"},
            "ExpressionAttributeValues": {":payload": {"S": event_payload}},
        }}

    def retry_notification(self, claim: Mapping[str, Any], *, now_epoch: int,
                           error_code: str) -> int:
        attempts = max(1, int(claim.get("attempts", 1)))
        code = error_code if isinstance(error_code, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", error_code) else "publish_failed"
        try:
            if attempts >= MAX_NOTIFICATION_ATTEMPTS:
                terminal_update = {"Update": {
                    "TableName": self._table,
                    "Key": self._key(str(claim["scope"]), str(claim["sk"])),
                    "UpdateExpression": "SET #status = :failed, completedAt = :now, lastError = :error REMOVE leaseUntil, leaseToken, nextAttemptAt, outboxPartition, outboxDueAt",
                    "ConditionExpression": "#status = :sending AND leaseToken = :token",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":failed": {"S": "failed"}, ":sending": {"S": "sending"},
                                                  ":now": {"N": str(now_epoch)}, ":error": {"S": code},
                                                  ":token": {"S": str(claim["token"])}}
                }}
                event_update = self._event_notification_update(claim, "failed")
                if event_update is None:
                    self._client.update_item(**terminal_update["Update"])
                else:
                    self._client.transact_write_items(
                        TransactItems=[terminal_update, event_update],
                        ClientRequestToken=str(claim["token"])[:36],
                    )
                return 0

            delay = min(3600, 60 * (2 ** min(attempts - 1, 6)))
            self._client.update_item(
                TableName=self._table,
                Key=self._key(str(claim["scope"]), str(claim["sk"])),
                UpdateExpression="SET #status = :pending, nextAttemptAt = :next, outboxPartition = :partition, outboxDueAt = :next, lastError = :error REMOVE leaseUntil, leaseToken",
                ConditionExpression="#status = :sending AND leaseToken = :token",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={":pending": {"S": "pending"}, ":sending": {"S": "sending"},
                                          ":partition": {"S": _outbox_partition(str(claim["scope"]), "pending")},
                                          ":next": {"N": str(now_epoch + delay)}, ":error": {"S": code},
                                          ":token": {"S": str(claim["token"])}},
            )
            return delay
        except Exception:
            raise RuntimeError("alert outbox retry update failed") from None
