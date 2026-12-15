"""Keep connections in DynamoDB, as the `ConnectionStore` of backend/connectors/aws/auth.py asks.

One item per connection, sk = connection#<id>. For AWS, the id comes from the external id. Going from pending to
connected is therefore one conditional write. The role ARN and the external id live in their own attributes,
never in `payload`, which is the only part the API returns.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable, Mapping

PENDING_SECONDS = 3600


def connection_id(external_id: str) -> str:
    return "aws-" + hashlib.sha256(external_id.encode()).hexdigest()[:12]


class DynamoConnectionStore:
    def __init__(self, client: Any, table: str, *, clock: Callable[[], float] = time.time) -> None:
        self._client, self._table, self._clock = client, table, clock

    def _key(self, workspace: str, id_: str) -> dict[str, Any]:
        return {"pk": {"S": f"ws#{workspace}"}, "sk": {"S": f"connection#{id_}"}}

    def _item(self, workspace: str, id_: str) -> Mapping[str, Any]:
        found = self._client.get_item(TableName=self._table, Key=self._key(workspace, id_), ConsistentRead=True)
        return found.get("Item") or {}

    def create_pending(self, workspace: str, external_id: str) -> None:
        self._client.put_item(
            TableName=self._table,
            Item={**self._key(workspace, connection_id(external_id)), "externalId": {"S": external_id},
                  "ttl": {"N": str(int(self._clock()) + PENDING_SECONDS)}},
            ConditionExpression="attribute_not_exists(sk)")

    def resolve(self, workspace: str, external_id: str, role_arn: str) -> Mapping[str, Any] | None:
        item = self._item(workspace, connection_id(external_id))
        if item.get("externalId", {}).get("S") != external_id:
            raise ValueError("unknown external id")
        if "payload" in item:
            if item["roleArn"]["S"] != role_arn:
                raise ValueError("external id already used by another role")
            return json.loads(item["payload"]["S"])
        if int(item["ttl"]["N"]) <= self._clock():   # DynamoDB deletes expired items late
            raise ValueError("expired external id")
        return None

    def complete(self, workspace: str, external_id: str, role_arn: str,
                 connection: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            self._client.update_item(
                TableName=self._table, Key=self._key(workspace, connection["id"]),
                UpdateExpression="SET payload = :payload, roleArn = :role REMOVE #ttl",
                ConditionExpression="externalId = :external AND attribute_not_exists(payload) AND #ttl > :now",
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={
                    ":payload": {"S": json.dumps(dict(connection))}, ":role": {"S": role_arn},
                    ":external": {"S": external_id}, ":now": {"N": str(int(self._clock()))}})
        except self._client.exceptions.ConditionalCheckFailedException:
            saved = self.resolve(workspace, external_id, role_arn)   # a concurrent retry may have saved it first
            if saved is None:
                raise ValueError("the connection could not be saved") from None
            return saved
        return connection

    def get_private_binding(self, workspace: str, connection_id: str) -> tuple[str, str]:
        item = self._item(workspace, connection_id)
        if "payload" not in item:
            raise ValueError("unknown connection")
        return item["roleArn"]["S"], item["externalId"]["S"]

    def save(self, workspace: str, connection: Mapping[str, Any]) -> None:
        """A Supabase or Firebase connection; its tokens are in Secrets Manager."""
        self._client.put_item(TableName=self._table, Item={**self._key(workspace, connection["id"]),
                                                          "payload": {"S": json.dumps(dict(connection))}})

    def update(self, workspace: str, connection: Mapping[str, Any]) -> None:
        """Change what is shown of a connection, unless it was deleted meanwhile."""
        try:
            self._client.update_item(
                TableName=self._table, Key=self._key(workspace, connection["id"]),
                UpdateExpression="SET payload = :payload", ConditionExpression="attribute_exists(payload)",
                ExpressionAttributeValues={":payload": {"S": json.dumps(dict(connection))}})
        except self._client.exceptions.ConditionalCheckFailedException:
            pass

    def list(self, workspace: str) -> list[dict[str, Any]]:
        """Connected accounts only: a pending one has nothing to show yet."""
        pages = self._client.get_paginator("query").paginate(
            TableName=self._table, ConsistentRead=True,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :sk)",
            ExpressionAttributeValues={":pk": {"S": f"ws#{workspace}"}, ":sk": {"S": "connection#"}})
        return [json.loads(item["payload"]["S"]) for page in pages for item in page["Items"] if "payload" in item]

    def delete(self, workspace: str, id_: str) -> bool:
        old = self._client.delete_item(TableName=self._table, Key=self._key(workspace, id_), ReturnValues="ALL_OLD")
        return bool(old.get("Attributes"))
