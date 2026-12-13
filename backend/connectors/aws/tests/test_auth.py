import copy
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from backend.connectors.aws.auth import AwsConnectConfig, AwsConnectionError, _SESSION_POLICY, assume_connected, assume_role, register_connection, start_connect

ROLE = "arn:aws:iam::111122223333:role/ClaudiosReadOnly"
PRINCIPAL = "arn:aws:iam::444455556666:role/ClaudiosApi"
CONFIG = AwsConnectConfig("us-east-2", "https://example-bucket.s3.us-east-2.amazonaws.com/connect-role.yaml?X=hello%2Fworld", PRINCIPAL)


class FakeStore:
    def __init__(self):
        self.pending = set()
        self.connections = []
        self.private = {}

    def create_pending(self, workspace, external_id):
        self.pending.add((workspace, external_id))

    def resolve(self, workspace, external_id, role_arn):
        entry = self.private.get((workspace, external_id))
        if entry:
            if entry["role_arn"] != role_arn:
                raise PermissionError("role mismatch")
            return entry["connection"]
        if (workspace, external_id) not in self.pending:
            raise PermissionError("pending connection unavailable")
        return None

    def get_private_binding(self, workspace, connection_id):
        for (scope, external_id), entry in self.private.items():
            if scope == workspace and entry["connection"]["id"] == connection_id:
                return entry["role_arn"], external_id
        raise PermissionError("connection unavailable")

    def complete(self, workspace, external_id, role_arn, connection):
        existing = self.resolve(workspace, external_id, role_arn)
        if existing is not None:
            return existing
        self.pending.remove((workspace, external_id))
        self.connections.append(copy.deepcopy(connection))
        self.private[(workspace, external_id)] = {"role_arn": role_arn, "connection": copy.deepcopy(connection)}
        return connection


def fake_sts():
    client = Mock()
    client.assume_role.return_value = {"Credentials": {"AccessKeyId": "example-access", "SecretAccessKey": "example-secret", "SessionToken": "example-token", "Expiration": "2030-01-01T00:00:00Z"}}
    return client


def aws_error(code):
    error = RuntimeError(code)
    error.response = {"Error": {"Code": code}}
    return error


class AwsConnectionTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.sts = fake_sts()
        self.allowed_external_ids = set()
        response = self.sts.assume_role.return_value

        def exact_trust(**kwargs):
            if kwargs.get("ExternalId") not in self.allowed_external_ids:
                raise aws_error("AccessDenied")
            return response

        self.sts.assume_role.side_effect = exact_trust

    def start(self, workspace="workspace-a"):
        result = start_connect(workspace=workspace, config=CONFIG, store=self.store)
        self.allowed_external_ids.add(result["externalId"])
        return result

    def register(self, external_id, workspace="workspace-a"):
        return register_connection(workspace=workspace, request={"roleArn": ROLE, "externalId": external_id},
                                   store=self.store, client=self.sts, connection_id="connection-1")

    def test_start_issues_unique_id_and_encodes_presigned_template_url(self):
        first, second = self.start(), self.start()
        self.assertNotEqual(first["externalId"], second["externalId"])
        self.assertNotEqual(parse_qs(urlsplit(first["url"]).fragment.split("?", 1)[1])["stackName"], parse_qs(urlsplit(second["url"]).fragment.split("?", 1)[1])["stackName"])
        params = parse_qs(urlsplit(first["url"]).fragment.split("?", 1)[1])
        self.assertEqual(params["templateURL"], [CONFIG.template_url])
        self.assertEqual(params["param_ExternalId"], [first["externalId"]])
        self.assertEqual(params["param_ClaudiosPrincipalArn"], [PRINCIPAL])
        self.assertIn(("workspace-a", first["externalId"]), self.store.pending)

    def test_register_success_never_returns_credentials_and_replay_fails(self):
        pending = self.start()
        connection = self.register(pending["externalId"])
        self.assertEqual(connection["status"], "connected")
        self.assertNotIn("externalAccountId", connection)
        self.assertNotIn("example-secret", repr(connection))
        self.assertNotIn("example-token", repr(self.store.connections))
        self.assertEqual(self.sts.assume_role.call_count, 3)
        probes = [call.kwargs for call in self.sts.assume_role.call_args_list]
        self.assertNotIn("ExternalId", probes[0])
        self.assertNotEqual(probes[1]["ExternalId"], pending["externalId"])
        self.assertEqual(probes[2]["ExternalId"], pending["externalId"])
        for args in probes:
            self.assertEqual(args["RoleArn"], ROLE)
            self.assertEqual(args["RoleSessionName"], "claudios-readonly")
            self.assertEqual(args["DurationSeconds"], 3600)
            self.assertEqual(args["Policy"], _SESSION_POLICY)
        self.assertEqual(self.register(pending["externalId"]), connection)
        self.assertEqual(self.sts.assume_role.call_count, 3)
        self.assertEqual(self.store.private[("workspace-a", pending["externalId"])]["role_arn"], ROLE)

    def test_cross_workspace_and_missing_id_rejected_before_sts(self):
        pending = self.start()
        with self.assertRaises(PermissionError):
            self.register(pending["externalId"], workspace="other")
        with self.assertRaises(PermissionError):
            self.register("x" * 32)
        self.sts.assume_role.assert_not_called()

    def test_sts_failure_does_not_consume_or_store(self):
        pending = self.start()
        self.sts.assume_role.side_effect = RuntimeError("AccessDenied")
        with self.assertRaises(RuntimeError):
            self.register(pending["externalId"])
        self.assertEqual(self.store.connections, [])
        self.assertIsNone(self.store.resolve("workspace-a", pending["externalId"], ROLE))

    def test_reconnect_and_retry_with_modified_fields(self):
        pending = self.start()
        self.register(pending["externalId"])
        assume_connected(workspace="workspace-a", connection_id="connection-1", store=self.store, client=self.sts)
        with self.assertRaises(PermissionError):
            assume_connected(workspace="other", connection_id="connection-1", store=self.store, client=self.sts)
        with self.assertRaises(ValueError):
            register_connection(workspace="workspace-a", request={"roleArn": ROLE, "externalId": pending["externalId"], "name": "changed"}, store=self.store, client=self.sts, connection_id="connection-1")

    def test_register_normalizes_name_and_deduplicates_regions_for_retries(self):
        pending = self.start()
        request = {"roleArn": ROLE, "externalId": pending["externalId"],
                   "name": "  Demo AWS  ", "regions": ["us-east-2", "eu-west-1", "us-east-2"]}
        connection = register_connection(workspace="workspace-a", request=request, store=self.store,
                                         client=self.sts, connection_id="connection-1")
        self.assertEqual(connection["name"], "Demo AWS")
        self.assertEqual(connection["regions"], ["us-east-2", "eu-west-1"])
        self.assertEqual(request["regions"], ["us-east-2", "eu-west-1", "us-east-2"])
        retry = dict(request, name="Demo AWS", regions=["us-east-2", "eu-west-1"])
        self.assertEqual(register_connection(workspace="workspace-a", request=retry, store=self.store,
                                             client=self.sts, connection_id="connection-1"), connection)
        self.assertEqual(self.sts.assume_role.call_count, 3)

    def test_whitespace_name_rejected_before_sts(self):
        pending = self.start()
        with self.assertRaisesRegex(ValueError, "invalid connection name or regions"):
            register_connection(workspace="workspace-a", request={"roleArn": ROLE,
                                "externalId": pending["externalId"], "name": "  \t "},
                                store=self.store, client=self.sts, connection_id="connection-1")
        self.assertIn(("workspace-a", pending["externalId"]), self.store.pending)
        self.sts.assume_role.assert_not_called()

    def test_expired_pending_and_bad_inputs_do_not_call_sts(self):
        pending = self.start()
        self.store.pending.remove(("workspace-a", pending["externalId"]))
        with self.assertRaises(PermissionError):
            self.register(pending["externalId"])
        for request in ({"roleArn": None, "externalId": "x" * 32},
                        {"roleArn": ROLE, "externalId": "bad"},
                        {"roleArn": ROLE, "externalId": "x" * 32, "name": False},
                        {"roleArn": ROLE, "externalId": "x" * 32, "regions": ["cn-north-1"]}):
            with self.assertRaises(ValueError):
                register_connection(workspace="workspace-a", request=request, store=self.store, client=self.sts, connection_id="connection-1")
        self.sts.assume_role.assert_not_called()

    def test_pending_expired_during_sts_is_not_committed(self):
        pending = self.start()
        response = self.sts.assume_role.return_value
        def expire(**kwargs):
            if kwargs.get("ExternalId") != pending["externalId"]:
                raise aws_error("AccessDenied")
            self.store.pending.remove(("workspace-a", pending["externalId"]))
            return response
        self.sts.assume_role.side_effect = expire
        with self.assertRaises(PermissionError):
            self.register(pending["externalId"])
        self.assertEqual(self.store.connections, [])

    def test_invalid_config_does_not_store_pending(self):
        bad = AwsConnectConfig("us-east-2", "https://example.com/file.yaml", PRINCIPAL)
        with self.assertRaises(ValueError):
            start_connect(workspace="workspace-a", config=bad, store=self.store)
        self.assertFalse(self.store.pending)
        with self.assertRaises(ValueError):
            start_connect(workspace="workspace-a", config=AwsConnectConfig("us-east-2", CONFIG.template_url, "arn:aws:iam::444455556666:root"), store=self.store)
        with self.assertRaises(ValueError):
            start_connect(workspace="workspace-a", config=AwsConnectConfig("cn-north-1", CONFIG.template_url, PRINCIPAL), store=self.store)

    def test_invalid_arn_and_incomplete_sts(self):
        with self.assertRaises(ValueError):
            assume_role(client=self.sts, role_arn="arn:aws:iam::111122223333:user/Alice", external_id="x" * 32)
        self.sts.assume_role.side_effect = None
        self.sts.assume_role.return_value = {"Credentials": {"AccessKeyId": "only"}}
        with self.assertRaises(ValueError):
            assume_role(client=self.sts, role_arn=ROLE, external_id="x" * 32)

    def test_malformed_sts_credentials_raise_value_error(self):
        self.sts.assume_role.side_effect = None
        for response in ({}, {"Credentials": None}, {"Credentials": []},
                         {"Credentials": "invalid"}, []):
            with self.subTest(response=response):
                self.sts.assume_role.return_value = response
                with self.assertRaisesRegex(ValueError, "STS returned incomplete credentials"):
                    assume_role(client=self.sts, role_arn=ROLE, external_id="x" * 32)

    def test_role_without_external_id_condition_is_rejected_before_storage(self):
        pending = self.start()
        self.sts.assume_role.side_effect = None
        with self.assertRaises(AwsConnectionError) as caught:
            self.register(pending["externalId"])
        self.assertEqual(caught.exception.code, "external_id_not_enforced")
        self.assertEqual(self.sts.assume_role.call_count, 1)
        self.assertEqual(self.store.connections, [])
        self.assertIn(("workspace-a", pending["externalId"]), self.store.pending)

    def test_role_accepting_any_external_id_is_rejected_before_storage(self):
        pending = self.start()
        response = self.sts.assume_role.return_value

        def wildcard_trust(**kwargs):
            if "ExternalId" not in kwargs:
                raise aws_error("AccessDenied")
            return response

        self.sts.assume_role.side_effect = wildcard_trust
        with self.assertRaises(AwsConnectionError) as caught:
            self.register(pending["externalId"])
        self.assertEqual(caught.exception.code, "external_id_not_enforced")
        self.assertEqual(self.sts.assume_role.call_count, 2)
        self.assertEqual(self.store.connections, [])

    def test_ambiguous_negative_probe_fails_closed(self):
        pending = self.start()
        self.sts.assume_role.side_effect = aws_error("ThrottlingException")
        with self.assertRaises(AwsConnectionError) as caught:
            self.register(pending["externalId"])
        self.assertEqual(caught.exception.code, "throttled")
        self.assertEqual(self.store.connections, [])
        self.assertIn(("workspace-a", pending["externalId"]), self.store.pending)


if __name__ == "__main__":
    unittest.main()
