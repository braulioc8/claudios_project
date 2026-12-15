import unittest

from backend.shared.redaction import redact_message


class RedactionTests(unittest.TestCase):
    def test_aws_account_ids_are_hidden(self):
        message = "denied: arn:aws:lambda:us-east-2:123456789012:function:api at 1765650000000, account 123456789012."
        self.assertEqual(redact_message(message), "denied: arn:aws:lambda:us-east-2:[redacted]:function:api "
                                                  "at 1765650000000, account [redacted].")

    def test_structured_and_unstructured_secrets_are_hidden(self):
        fake_aws_key = "AKIA" + "X" * 16
        fake_google_oauth_token = "ya29." + "g" * 40
        source = (
            'ERROR password="two words" token=very-private-value '
            'Authorization: Bearer header.payload.signature '
            f'email=person@example.org {fake_aws_key} eyJabc.eyJdef.signature {fake_google_oauth_token}'
        )
        redacted = redact_message(source)
        for secret in (
            "two words", "very-private-value", "header.payload.signature",
            "person@example.org", fake_aws_key, "eyJabc.eyJdef.signature",
            fake_google_oauth_token,
        ):
            self.assertNotIn(secret, redacted)
        self.assertIn("password=\"[redacted]\"", redacted)
        self.assertIn("email=[redacted]", redacted)
        self.assertEqual(redacted, redact_message(redacted))

    def test_json_query_parameter_and_private_key(self):
        source = (
            '{"api_key":"sensitive data","status":"ok"} '
            'https://example.org/?token=another-secret&mode=read '
            '-----BEGIN PRIVATE KEY-----\nprivate-content\n-----END PRIVATE KEY-----'
        )
        redacted = redact_message(source)
        self.assertNotIn("sensitive data", redacted)
        self.assertNotIn("another-secret", redacted)
        self.assertNotIn("private-content", redacted)
        self.assertIn('"api_key":"[redacted]"', redacted)
        self.assertIn("mode=read", redacted)

    def test_plain_message_and_wrong_type(self):
        self.assertEqual("Lambda completed", redact_message("Lambda completed"))
        with self.assertRaises(TypeError):
            redact_message(None)

    def test_escaped_quote_inside_secret(self):
        source = '{"password":"abc\\\"def"} status=ok'
        redacted = redact_message(source)
        self.assertNotIn("abc", redacted)
        self.assertNotIn("def", redacted)
        self.assertIn('"password":"[redacted]"', redacted)

    def test_aws_named_credentials_are_hidden(self):
        source = "AWS_SECRET_ACCESS_KEY=hidden-aws-secret session_token=short-token"
        redacted = redact_message(source)
        self.assertNotIn("hidden-aws-secret", redacted)
        self.assertNotIn("short-token", redacted)

    def test_claudios_write_headers_and_keys_are_hidden(self):
        source = ('headers={"x-claudios-key":"private-header"} '
                  "team_key=private-team-key write-key='private-write-key'")
        redacted = redact_message(source)
        for secret in ("private-header", "private-team-key", "private-write-key"):
            self.assertNotIn(secret, redacted)
        self.assertIn('"x-claudios-key":"[redacted]"', redacted)
        self.assertIn("team_key=[redacted]", redacted)
        self.assertIn("write-key='[redacted]'", redacted)

    def test_unquoted_secrets_preserve_closing_delimiters(self):
        self.assertEqual("(apikey=[redacted])", redact_message("(apikey=secret)"))
        self.assertEqual("[api_key=[redacted]]", redact_message("[api_key=secret]"))
        self.assertEqual("token=[redacted]", redact_message("token=prefix)secret"))
        self.assertEqual("token=[redacted]", redact_message("token=[redacted]secret"))
        self.assertEqual("token=[redacted]", redact_message("token=[redacted]"))


if __name__ == "__main__":
    unittest.main()
