from unittest import TestCase
from unittest.mock import Mock

from backend.functions.api.providers import build_accounts


class ProviderFactoryTests(TestCase):
    def test_shared_factory_exposes_same_assume_role_and_oauth_providers(self):
        boto3 = Mock()
        environ = {
            "AWS_REGION": "us-east-2",
            "CONNECT_TEMPLATE_URL": "https://example.test/connect-role.yaml",
            "PRINCIPAL_ARN": "arn:aws:iam::123456789012:role/claudios-api",
            "SUPABASE_CLIENT_ID": "supabase-client",
            "SUPABASE_CLIENT_SECRET_ARN": "arn:aws:secretsmanager:us-east-2:123456789012:secret:supabase-oauth",
            "SUPABASE_PROJECT": "project-ref",
            "FIREBASE_CLIENT_ID": "firebase-client",
            "FIREBASE_CLIENT_SECRET": "firebase-secret",
            "FIREBASE_PROJECT": "project-id",
        }

        secrets_client = Mock()
        secrets_client.get_secret_value.return_value = {"SecretString": "supabase-secret"}
        boto3.client.return_value = secrets_client

        accounts = build_accounts(boto3=boto3, dynamo=Mock(), workspace="demo", table_name="app",
                                  cache_table_name="cache", base_url="https://api.example.test",
                                  environ=environ)

        self.assertTrue(accounts.can_connect("aws"))
        self.assertEqual(accounts._providers["aws"]._connect.principal_arn, environ["PRINCIPAL_ARN"])
        self.assertTrue(accounts.can_connect("supabase"))
        self.assertTrue(accounts.can_connect("firebase"))
        self.assertEqual(accounts._providers["supabase"]._config.client_secret, "supabase-secret")
        secrets_client.get_secret_value.assert_called_once_with(SecretId=environ["SUPABASE_CLIENT_SECRET_ARN"])
        self.assertEqual(boto3.client.call_count, 1)

    def test_transient_supabase_secret_failure_is_retried_without_disabling_aws(self):
        boto3 = Mock()
        secrets_client = Mock()
        secrets_client.get_secret_value.side_effect = [
            RuntimeError("do not log secret material"), {"SecretString": "supabase-secret"}
        ]
        boto3.client.return_value = secrets_client
        environ = {
            "AWS_REGION": "us-east-2",
            "CONNECT_TEMPLATE_URL": "https://example.test/connect-role.yaml",
            "PRINCIPAL_ARN": "arn:aws:iam::123456789012:role/claudios-api",
            "SUPABASE_CLIENT_ID": "supabase-client",
            "SUPABASE_CLIENT_SECRET_ARN": "arn:aws:secretsmanager:us-east-2:123456789012:secret:supabase-oauth",
        }

        accounts = build_accounts(boto3=boto3, dynamo=Mock(), workspace="demo", table_name="app",
                                  cache_table_name="cache", base_url="https://api.example.test",
                                  environ=environ)

        self.assertTrue(accounts.can_connect("aws"))
        self.assertFalse(accounts.can_connect("supabase"))
        self.assertTrue(accounts.can_connect("supabase"))
        self.assertEqual(accounts._providers["supabase"]._config.client_secret, "supabase-secret")
        self.assertEqual(secrets_client.get_secret_value.call_count, 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
