from unittest import TestCase
from unittest.mock import Mock

from botocore.exceptions import ClientError

from backend.functions.api.oauth_settings import OAuthClientSecretError, load_oauth_client_secret


class OAuthClientSecretTests(TestCase):
    def test_loads_secret_by_arn_without_exposing_it_in_configuration(self):
        secrets = Mock()
        secrets.get_secret_value.return_value = {"SecretString": "client-secret"}

        value = load_oauth_client_secret(
            "supabase",
            environ={"SUPABASE_CLIENT_SECRET_ARN": "arn:aws:secretsmanager:us-east-2:123456789012:secret:oauth"},
            secrets_client=secrets,
        )

        self.assertEqual(value, "client-secret")
        secrets.get_secret_value.assert_called_once_with(
            SecretId="arn:aws:secretsmanager:us-east-2:123456789012:secret:oauth"
        )

    def test_uses_local_environment_secret_only_when_no_arn_is_configured(self):
        secrets = Mock()

        value = load_oauth_client_secret(
            "supabase", environ={"SUPABASE_CLIENT_SECRET": "local-secret"}, secrets_client=secrets
        )

        self.assertEqual(value, "local-secret")
        secrets.get_secret_value.assert_not_called()

    def test_sanitizes_secret_manager_errors(self):
        secrets = Mock()
        secrets.get_secret_value.side_effect = RuntimeError("provider response included secret-value")

        with self.assertRaisesRegex(RuntimeError, "configured supabase OAuth client secret is unavailable") as caught:
            load_oauth_client_secret(
                "supabase", environ={"SUPABASE_CLIENT_SECRET_ARN": "secret-arn"}, secrets_client=secrets
            )

        self.assertNotIn("secret-value", str(caught.exception))
        self.assertEqual(caught.exception.reason, "provider_error")

    def test_classifies_throttling_as_retryable_without_exposing_error_details(self):
        secrets = Mock()
        secrets.get_secret_value.side_effect = ClientError(
            {"Error": {"Code": "ThrottlingException", "Message": "secret-value"}}, "GetSecretValue"
        )

        with self.assertRaises(OAuthClientSecretError) as caught:
            load_oauth_client_secret(
                "supabase", environ={"SUPABASE_CLIENT_SECRET_ARN": "secret-arn"}, secrets_client=secrets
            )

        self.assertEqual(caught.exception.reason, "ThrottlingException")
        self.assertEqual(caught.exception.code, "client_secret_unavailable")
        self.assertNotIn("secret-value", str(caught.exception))

    def test_rejects_missing_or_non_string_secret_values(self):
        for response in ({}, {"SecretString": ""}, {"SecretBinary": b"binary-secret"}):
            with self.subTest(response=response):
                secrets = Mock()
                secrets.get_secret_value.return_value = response

                with self.assertRaisesRegex(RuntimeError, "configured supabase OAuth client secret is unavailable"):
                    load_oauth_client_secret(
                        "supabase", environ={"SUPABASE_CLIENT_SECRET_ARN": "secret-arn"}, secrets_client=secrets
                    )


if __name__ == "__main__":
    import unittest
    unittest.main()
