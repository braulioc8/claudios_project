"""Persist what the workspace owns (alert rules, pinned widgets) in DynamoDB.

One item per document: pk = workspace, sk = kind#id, and the document as JSON in `payload`
(DynamoDB rejects Python floats, and a threshold may be one).
"""
from __future__ import annotations

import json
from typing import Any, Protocol


class Store(Protocol):
    def get(self, sk: str) -> dict[str, Any] | None: ...

    def list(self, prefix: str) -> list[dict[str, Any]]: ...

    def put(self, sk: str, document: dict[str, Any]) -> None: ...

    def delete(self, sk: str) -> bool:
        """Remove a document; False when it did not exist."""
        ...


class MemoryStore:
    """For tests and the local server: lasts as long as the process."""

    def __init__(self) -> None:
        self._items: dict[str, str] = {}

    def get(self, sk: str) -> dict[str, Any] | None:
        return json.loads(self._items[sk]) if sk in self._items else None

    def list(self, prefix: str) -> list[dict[str, Any]]:
        return [json.loads(v) for k, v in sorted(self._items.items()) if k.startswith(prefix)]

    def put(self, sk: str, document: dict[str, Any]) -> None:
        self._items[sk] = json.dumps(document)

    def delete(self, sk: str) -> bool:
        return self._items.pop(sk, None) is not None


class DynamoStore:
    def __init__(self, client: Any, table: str, workspace: str) -> None:
        self._client, self._table, self._pk = client, table, {"S": f"ws#{workspace}"}

    def _key(self, sk: str) -> dict[str, Any]:
        return {"pk": self._pk, "sk": {"S": sk}}

    def get(self, sk: str) -> dict[str, Any] | None:
        item = self._client.get_item(TableName=self._table, Key=self._key(sk), ConsistentRead=True).get("Item")
        return json.loads(item["payload"]["S"]) if item else None

    def list(self, prefix: str) -> list[dict[str, Any]]:
        request: dict[str, Any] = {
            "TableName": self._table,
            "KeyConditionExpression": "pk = :pk AND begins_with(sk, :sk)",
            "ExpressionAttributeValues": {":pk": self._pk, ":sk": {"S": prefix}},
            "ConsistentRead": True,
        }
        documents: list[dict[str, Any]] = []
        while True:
            page = self._client.query(**request)
            documents += [json.loads(item["payload"]["S"]) for item in page["Items"]]
            if not page.get("LastEvaluatedKey"):
                return documents
            request["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def put(self, sk: str, document: dict[str, Any]) -> None:
        self._client.put_item(TableName=self._table, Item={**self._key(sk), "payload": {"S": json.dumps(document)}})

    def delete(self, sk: str) -> bool:
        old = self._client.delete_item(TableName=self._table, Key=self._key(sk), ReturnValues="ALL_OLD")
        return bool(old.get("Attributes"))
