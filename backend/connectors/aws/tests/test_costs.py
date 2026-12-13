"""Unit tests for backend/connectors/aws/costs.py using mocks and botocore Stubber."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import boto3
from botocore.stub import Stubber
from jsonschema import Draft202012Validator
import yaml

from backend.connectors.aws.costs import (
    COST_EXPLORER_REGION,
    DynamoDBCostCache,
    InMemoryCostCache,
    costs,
)

REPO_ROOT = Path(__file__).resolve().parents[4]

CONNECTION = {
    "id": "conn-aws-1",
    "provider": "aws",
    "name": "claudios-demo",
    "status": "connected",
    "regions": ["us-east-2"],
}


def _cost_item_list_validator() -> Draft202012Validator:
    spec = yaml.safe_load((REPO_ROOT / "contract" / "openapi.yaml").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    schema = {
        "type": "array",
        "items": {"$ref": "#/components/schemas/CostItem"},
        "components": {"schemas": schemas},
    }
    return Draft202012Validator(schema)


class AwsCostsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 12, 18, 0, 0, tzinfo=timezone.utc)
        self.validator = _cost_item_list_validator()

    def test_costs_normalizes_aggregates_and_validates_against_contract(self) -> None:
        client = Mock()
        client.get_cost_and_usage.side_effect = [
            {
                "NextPageToken": "page-2",
                "ResultsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-11-01", "End": "2026-12-01"},
                        "Groups": [
                            {
                                "Keys": ["AWS Lambda"],
                                "Metrics": {"UnblendedCost": {"Amount": "0.15", "Unit": "USD"}},
                            },
                            {
                                "Keys": ["Amazon Elastic Compute Cloud - Compute"],
                                "Metrics": {"UnblendedCost": {"Amount": "1.10", "Unit": "USD"}},
                            },
                            {
                                "Keys": ["Amazon Simple Storage Service"],
                                "Metrics": {"UnblendedCost": {"Amount": "0.00", "Unit": "USD"}},
                            },
                        ],
                    }
                ],
            },
            {
                "ResultsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-12-01", "End": "2026-12-13"},
                        "Groups": [
                            {
                                "Keys": ["AWS Lambda"],
                                "Metrics": {"UnblendedCost": {"Amount": "0.27", "Unit": "USD"}},
                            },
                            {
                                "Keys": ["EC2 - Other"],
                                "Metrics": {"UnblendedCost": {"Amount": "0.40", "Unit": "USD"}},
                            },
                            {
                                "Keys": ["Amazon CloudWatch"],
                                "Metrics": {"UnblendedCost": {"Amount": "0.08", "Unit": "USD"}},
                            },
                        ],
                    }
                ],
            },
        ]

        seen_regions: list[str] = []

        def factory(conn: dict, region: str) -> Mock:
            seen_regions.append(region)
            return client

        result = costs(
            CONNECTION,
            "2026-11-01",
            "2026-12-12",
            client_factory=factory,
            now=self.now,
        )

        self.assertEqual(seen_regions, [COST_EXPLORER_REGION])
        self.assertEqual(client.get_cost_and_usage.call_count, 2)
        first_call = client.get_cost_and_usage.call_args_list[0].kwargs
        self.assertEqual(first_call["TimePeriod"], {"Start": "2026-11-01", "End": "2026-12-13"})
        self.assertEqual(first_call["Granularity"], "MONTHLY")
        self.assertEqual(first_call["Metrics"], ["UnblendedCost"])
        self.assertEqual(first_call["GroupBy"], [{"Type": "DIMENSION", "Key": "SERVICE"}])

        # Sorted descending by amountUsd; $0.00 S3 omitted; EC2 aliases merged.
        self.assertEqual(
            [(item["service"], item["amountUsd"]) for item in result],
            [
                ("AWS/EC2", 1.5),
                ("AWS/Lambda", 0.42),
                ("Amazon CloudWatch", 0.08),
            ],
        )
        for item in result:
            self.assertEqual(item["periodStart"], "2026-11-01")
            self.assertEqual(item["periodEnd"], "2026-12-12")
            self.assertEqual(item["provenance"], {"origin": "real", "fetchedAt": "2026-12-12T18:00:00Z"})

        errors = list(self.validator.iter_errors(result))
        self.assertEqual(errors, [])

    def test_single_day_range_uses_exclusive_next_day_end(self) -> None:
        client = Mock()
        client.get_cost_and_usage.return_value = {"ResultsByTime": []}

        result = costs(
            CONNECTION,
            date(2026, 12, 12),
            date(2026, 12, 12),
            client_factory=lambda _c, _r: client,
            now=self.now,
        )

        self.assertEqual(result, [])
        kwargs = client.get_cost_and_usage.call_args.kwargs
        self.assertEqual(kwargs["TimePeriod"], {"Start": "2026-12-12", "End": "2026-12-13"})

    def test_in_memory_cache_hit_preserves_provenance_and_expires_after_ttl(self) -> None:
        client = Mock()
        client.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "Groups": [
                        {
                            "Keys": ["Amazon Bedrock"],
                            "Metrics": {"UnblendedCost": {"Amount": "1.87", "Unit": "USD"}},
                        }
                    ]
                }
            ]
        }
        cache = InMemoryCostCache()

        first = costs(
            CONNECTION,
            "2026-12-01",
            "2026-12-12",
            client_factory=lambda _c, _r: client,
            cache=cache,
            workspace="ws-1",
            ttl_seconds=300,
            now=self.now,
        )
        # Mutating caller result must not corrupt cached payload.
        first[0]["amountUsd"] = 999.0

        second = costs(
            CONNECTION,
            "2026-12-01",
            "2026-12-12",
            client_factory=lambda _c, _r: client,
            cache=cache,
            workspace="ws-1",
            ttl_seconds=300,
            now=self.now + timedelta(seconds=120),
        )
        self.assertEqual(client.get_cost_and_usage.call_count, 1)
        self.assertEqual(second[0]["amountUsd"], 1.87)
        self.assertEqual(second[0]["provenance"]["fetchedAt"], "2026-12-12T18:00:00Z")

        # After TTL expiration, Cost Explorer is queried again.
        third_time = self.now + timedelta(seconds=301)
        third = costs(
            CONNECTION,
            "2026-12-01",
            "2026-12-12",
            client_factory=lambda _c, _r: client,
            cache=cache,
            workspace="ws-1",
            ttl_seconds=300,
            now=third_time,
        )
        self.assertEqual(client.get_cost_and_usage.call_count, 2)
        self.assertEqual(third[0]["provenance"]["fetchedAt"], "2026-12-12T18:05:01Z")

    def test_cost_explorer_botocore_stub_success_and_client_error(self) -> None:
        ce_client = boto3.client(
            "ce",
            region_name="us-east-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        expected_params = {
            "TimePeriod": {"Start": "2026-12-01", "End": "2026-12-13"},
            "Granularity": "MONTHLY",
            "Metrics": ["UnblendedCost"],
            "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
        }
        with Stubber(ce_client) as stub:
            stub.add_response(
                "get_cost_and_usage",
                {
                    "ResultsByTime": [
                        {
                            "TimePeriod": {"Start": "2026-12-01", "End": "2026-12-13"},
                            "Groups": [
                                {
                                    "Keys": ["AWS Lambda"],
                                    "Metrics": {"UnblendedCost": {"Amount": "0.42", "Unit": "USD"}},
                                }
                            ],
                        }
                    ]
                },
                expected_params=expected_params,
            )
            items = costs(
                CONNECTION,
                "2026-12-01",
                "2026-12-12",
                client_factory=lambda _c, _r: ce_client,
                now=self.now,
            )
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["service"], "AWS/Lambda")
            self.assertEqual(items[0]["amountUsd"], 0.42)
            stub.assert_no_pending_responses()

        with Stubber(ce_client) as stub:
            stub.add_client_error(
                "get_cost_and_usage",
                service_error_code="AccessDeniedException",
                expected_params=expected_params,
            )
            with self.assertRaises(RuntimeError) as caught:
                costs(
                    CONNECTION,
                    "2026-12-01",
                    "2026-12-12",
                    client_factory=lambda _c, _r: ce_client,
                    now=self.now,
                )
            self.assertIn("Cost Explorer", str(caught.exception))
            stub.assert_no_pending_responses()

    def test_dynamodb_cache_botocore_stub_miss_put_hit_and_expired_item(self) -> None:
        ddb_client = boto3.client(
            "dynamodb",
            region_name="us-east-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        cache = DynamoDBCostCache(ddb_client, "claudios-cache")
        ce_client = Mock()
        ce_client.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "Groups": [
                        {
                            "Keys": ["Amazon DynamoDB"],
                            "Metrics": {"UnblendedCost": {"Amount": "0.05", "Unit": "USD"}},
                        }
                    ]
                }
            ]
        }

        now_epoch = int(self.now.timestamp())
        ttl_epoch = now_epoch + 600
        cache_key = "costs#conn-aws-1#2026-12-01#2026-12-12"
        expected_items = [
            {
                "connectionId": "conn-aws-1",
                "provider": "aws",
                "service": "AWS/DynamoDB",
                "amountUsd": 0.05,
                "periodStart": "2026-12-01",
                "periodEnd": "2026-12-12",
                "provenance": {"origin": "real", "fetchedAt": "2026-12-12T18:00:00Z"},
            }
        ]
        serialized = json.dumps(expected_items, separators=(",", ":"))

        with Stubber(ddb_client) as stub:
            # 1) Cache miss -> CE call -> put_item
            stub.add_response(
                "get_item",
                {},
                expected_params={"TableName": "claudios-cache", "Key": {"pk": {"S": cache_key}}},
            )
            stub.add_response(
                "put_item",
                {},
                expected_params={
                    "TableName": "claudios-cache",
                    "Item": {
                        "pk": {"S": cache_key},
                        "payload": {"S": serialized},
                        "ttl": {"N": str(ttl_epoch)},
                    },
                },
            )
            # 2) Cache hit before TTL
            stub.add_response(
                "get_item",
                {
                    "Item": {
                        "pk": {"S": cache_key},
                        "payload": {"S": serialized},
                        "ttl": {"N": str(ttl_epoch)},
                    }
                },
                expected_params={"TableName": "claudios-cache", "Key": {"pk": {"S": cache_key}}},
            )
            # 3) Expired item in DynamoDB (not yet reaped asynchronously) -> ignored -> CE + put_item
            stub.add_response(
                "get_item",
                {
                    "Item": {
                        "pk": {"S": cache_key},
                        "payload": {"S": serialized},
                        "ttl": {"N": str(now_epoch + 60)},
                    }
                },
                expected_params={"TableName": "claudios-cache", "Key": {"pk": {"S": cache_key}}},
            )
            stub.add_response(
                "put_item",
                {},
                expected_params={
                    "TableName": "claudios-cache",
                    "Item": {
                        "pk": {"S": cache_key},
                        "payload": {"S": json.dumps([
                            {
                                **expected_items[0],
                                "provenance": {"origin": "real", "fetchedAt": "2026-12-12T18:10:00Z"},
                            }
                        ], separators=(",", ":"))},
                        "ttl": {"N": str(now_epoch + 1200)},
                    },
                },
            )

            first = costs(
                CONNECTION,
                "2026-12-01",
                "2026-12-12",
                client_factory=lambda _c, _r: ce_client,
                cache=cache,
                ttl_seconds=600,
                now=self.now,
            )
            second = costs(
                CONNECTION,
                "2026-12-01",
                "2026-12-12",
                client_factory=lambda _c, _r: ce_client,
                cache=cache,
                ttl_seconds=600,
                now=self.now + timedelta(seconds=60),
            )
            third = costs(
                CONNECTION,
                "2026-12-01",
                "2026-12-12",
                client_factory=lambda _c, _r: ce_client,
                cache=cache,
                ttl_seconds=600,
                now=self.now + timedelta(seconds=600),
            )

            self.assertEqual(first, expected_items)
            self.assertEqual(second, expected_items)
            self.assertEqual(ce_client.get_cost_and_usage.call_count, 2)
            self.assertEqual(third[0]["provenance"]["fetchedAt"], "2026-12-12T18:10:00Z")
            stub.assert_no_pending_responses()

    def test_validation_and_error_guards(self) -> None:
        client = Mock()

        for bad_conn in (
            {"id": "c1", "provider": "supabase", "status": "connected"},
            {"id": "c1", "provider": "aws", "status": "error"},
            {"id": "", "provider": "aws", "status": "connected"},
        ):
            with self.assertRaises(ValueError):
                costs(bad_conn, "2026-12-01", "2026-12-12", client_factory=lambda _c, _r: client, now=self.now)

        with self.assertRaises(ValueError):
            costs(CONNECTION, "2026-12-12", "2026-12-01", client_factory=lambda _c, _r: client, now=self.now)

        with self.assertRaises(ValueError):
            costs(CONNECTION, "not-a-date", "2026-12-12", client_factory=lambda _c, _r: client, now=self.now)

        with self.assertRaises(ValueError):
            costs(CONNECTION, self.now, "2026-12-12", client_factory=lambda _c, _r: client, now=self.now)

        with self.assertRaises(ValueError):
            costs(CONNECTION, "2026-12-01", "2026-12-12", client_factory=lambda _c, _r: client, ttl_seconds=30, now=self.now)

        with self.assertRaises(ValueError):
            costs(CONNECTION, "2026-12-01", "2026-12-12", client_factory=lambda _c, _r: client, now=datetime(2026, 12, 12))

        client.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "Groups": [
                        {
                            "Keys": ["AWS Lambda"],
                            "Metrics": {"UnblendedCost": {"Amount": "1.0", "Unit": "EUR"}},
                        }
                    ]
                }
            ]
        }
        with self.assertRaises(RuntimeError):
            costs(CONNECTION, "2026-12-01", "2026-12-12", client_factory=lambda _c, _r: client, now=self.now)

        client.get_cost_and_usage.return_value = {"NextPageToken": "dup", "ResultsByTime": []}
        with self.assertRaises(RuntimeError):
            costs(CONNECTION, "2026-12-01", "2026-12-12", client_factory=lambda _c, _r: client, now=self.now)


if __name__ == "__main__":
    unittest.main()
