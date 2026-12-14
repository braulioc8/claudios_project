"""Deployment wiring for the API's provider and optional features."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

import boto3

from backend.functions.api import handler


class HandlerWiringTests(unittest.TestCase):
    def tearDown(self) -> None:
        handler._app.cache_clear()

    @patch.dict(os.environ, {
        "TABLE_NAME": "app-table",
        "WORKSPACE": "demo",
        "WRITE_KEY": "test-write-key",
        "CACHE_TABLE_NAME": "cache-table",
        "AWS_REGION": "us-east-2",
        "PRINCIPAL_ARN": "arn:aws:iam::123456789012:role/api",
        "CONNECT_TEMPLATE_URL": "https://example.test/connect-role.yaml",
        "DASHBOARD_URL": "https://example.test",
        "ALERT_EMAIL": "notify@example.test",
        "PUBLIC_AWS_CONNECTION_ID": "aws-demo",
        "PUBLIC_CONNECTION_IDS": "firebase-demo, supabase-demo",
        "COPILOT_MODEL": "amazon.nova-lite-v1:0",
        "COPILOT_DAILY_QUESTIONS": "10",
    }, clear=False)
    def test_app_receives_alert_email_and_copilot_with_connected_accounts(self) -> None:
        dynamo = Mock(name="dynamodb")
        bedrock = Mock(name="bedrock")
        connections = Mock(name="connections")
        aws_provider = Mock(name="aws-provider")
        accounts = Mock(name="accounts")
        with (
            patch.object(boto3, "client", side_effect=lambda service, **_: bedrock if service == "bedrock-runtime" else dynamo),
            patch.object(handler, "DynamoStore", return_value=Mock(name="store")),
            patch.object(handler, "DynamoConnectionStore", return_value=connections),
            patch.object(handler, "DynamoDBCostCache", return_value=Mock(name="cost-cache")),
            patch.object(handler, "AwsConnectConfig", return_value=Mock(name="connect-config")),
            patch.object(handler, "AwsAccounts", return_value=aws_provider),
            patch.object(handler, "Accounts", return_value=accounts) as accounts_factory,
            patch.object(handler, "Assistant") as copilot_factory,
        ):
            handler._app.cache_clear()
            app = handler._app("https://api.example.test")

        self.assertEqual(app._alert_email, "notify@example.test")
        self.assertEqual(app._public_aws_connection_id, "aws-demo")
        self.assertEqual(app._public_connection_ids, {"firebase-demo", "supabase-demo"})
        self.assertIs(app._copilot, copilot_factory.return_value)
        accounts_factory.assert_called_once_with("demo", connections, {"aws": aws_provider})

    @patch.dict(os.environ, {
        "TABLE_NAME": "app-table",
        "WORKSPACE": "demo",
        "WRITE_KEY": "test-write-key",
        "CACHE_TABLE_NAME": "cache-table",
        "AWS_REGION": "us-east-2",
        "PRINCIPAL_ARN": "arn:aws:iam::123456789012:role/api",
        "CONNECT_TEMPLATE_URL": "https://example.test/connect-role.yaml",
        "DASHBOARD_URL": "https://example.test",
        "ALERT_EMAIL": "notify@example.test",
        "PROBE_FUNCTION_ARN": "arn:aws:lambda:us-east-2:123456789012:function:claudios-demo-chaos",
        "COPILOT_MODEL": "amazon.nova-lite-v1:0",
        "COPILOT_DAILY_QUESTIONS": "10",
    }, clear=False)
    def test_app_wires_alerts_copilot_and_simulator_together(self) -> None:
        dynamo = Mock(name="dynamodb")
        bedrock = Mock(name="bedrock")
        with (
            patch.object(boto3, "client", side_effect=lambda service, **_: bedrock if service == "bedrock-runtime" else dynamo),
            patch.object(handler, "DynamoStore", return_value=Mock(name="store")),
            patch.object(handler, "DynamoConnectionStore", return_value=Mock(name="connections")),
            patch.object(handler, "DynamoDBCostCache", return_value=Mock(name="cost-cache")),
            patch.object(handler, "AwsConnectConfig", return_value=Mock(name="connect-config")),
            patch.object(handler, "AwsAccounts", return_value=Mock(name="aws-provider")),
            patch.object(handler, "Accounts", return_value=Mock(name="accounts")),
            patch.object(handler, "DynamoSimulationCooldown") as cooldown_factory,
            patch.object(handler, "Assistant") as copilot_factory,
        ):
            handler._app.cache_clear()
            app = handler._app("https://api.example.test")

        self.assertEqual(app._alert_email, "notify@example.test")
        self.assertIs(app._copilot, copilot_factory.return_value)
        self.assertIsNotNone(app._simulator)
        cooldown_factory.assert_called_once_with(dynamo, "app-table", "demo")


if __name__ == "__main__":
    unittest.main()
