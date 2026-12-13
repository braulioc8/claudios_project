import importlib.util
import unittest

HAS_BOTO = importlib.util.find_spec("boto3") is not None
if HAS_BOTO:
    import boto3
    from botocore.exceptions import ClientError
    from botocore.stub import Stubber

from backend.connectors.aws.auth import AwsConnectionError, _SESSION_POLICY, assume_role


@unittest.skipUnless(HAS_BOTO, "install boto3 to run the STS protocol test")
class StsStubTests(unittest.TestCase):
    def test_access_denied_is_propagated_without_aws_calls(self):
        client = boto3.client("sts", region_name="us-east-2", aws_access_key_id="testing", aws_secret_access_key="testing")
        args = {"RoleArn": "arn:aws:iam::111122223333:role/ClaudiosReadOnly", "RoleSessionName": "claudios-readonly", "ExternalId": "x" * 32, "DurationSeconds": 3600, "Policy": _SESSION_POLICY}
        with Stubber(client) as stub:
            stub.add_client_error("assume_role", service_error_code="AccessDenied", expected_params=args)
            with self.assertRaises(AwsConnectionError) as caught:
                assume_role(client=client, role_arn=args["RoleArn"], external_id=args["ExternalId"])
            self.assertEqual(caught.exception.code, "access_denied")
            self.assertNotIn(args["RoleArn"], str(caught.exception))
            stub.assert_no_pending_responses()


if __name__ == "__main__":
    unittest.main()
