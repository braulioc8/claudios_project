"""The API with Supabase and Firebase connected: real connectors and storage, simulated provider answers."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from urllib.parse import parse_qs, urlsplit

import boto3
from moto import mock_aws

from backend.connectors import firebase, supabase
from backend.functions.api.accounts import Accounts
from backend.functions.api.app import App
from backend.functions.api.connections import DynamoConnectionStore
from backend.functions.api.handler import respond
from backend.functions.api.oauth import OAuthAccounts
from backend.functions.api.oauth_settings import OAuthClientSecretError
from backend.functions.api.store import MemoryStore
from backend.functions.api.tests.test_api import KEY, check

SCOPES = {"supabase": "projects:read analytics:read", "firebase": " ".join(firebase.REQUIRED_GOOGLE_SCOPES)}


class FakeProviders:
    """Supabase and Google. A refresh token works once, as in Supabase."""

    def __init__(self):
        self.now = datetime.now(timezone.utc)
        self.projects = {"supabase": ["sb-ref"], "firebase": ["fb-project"]}
        self.down, self.access, self.refresh, self.grants = set(), {}, {}, 0

    def request(self, method, url, *, headers=None, params=None, data=None, json_body=None, timeout_seconds=10.0):
        provider = "supabase" if "supabase" in url else "firebase"
        if "token" in url:
            if data["grant_type"] == "refresh_token" and data["refresh_token"] != self.refresh.get(provider):
                return 400, "{}"
            self.grants += 1
            self.access[provider], self.refresh[provider] = f"access-{self.grants}", f"refresh-{self.grants}"
            return 200, json.dumps({"access_token": self.access[provider], "refresh_token": self.refresh[provider],
                                    "expires_in": 3600, "scope": SCOPES[provider]})
        if headers["Authorization"] != f"Bearer {self.access[provider]}":
            return 401, "{}"
        if provider in self.down:
            return 429, "{}"
        at = self.now.isoformat().replace("+00:00", "Z")
        if url.endswith("/v1/projects"):
            return 200, json.dumps([{"id": ref, "name": ref, "status": "ACTIVE_HEALTHY"} for ref in self.projects[provider]])
        if url.endswith("/v1beta1/projects"):
            return 200, json.dumps({"results": [{"projectId": id_, "state": "ACTIVE"} for id_ in self.projects[provider]]})
        if url.endswith("/endpoints/metrics"):
            return 200, "pg_stat_database_numbackends 7\n"
        if url.endswith("/endpoints/logs"):
            return 200, json.dumps({"result": [{"timestamp": at, "event_message": "ERROR token=abc", "source": "postgres_logs"}]})
        if url.endswith("/metricDescriptors"):
            return 200, json.dumps({"metricDescriptors": [{"type": "firestore.googleapis.com/document/read_count"}]})
        if url.endswith("/timeSeries"):
            return 200, json.dumps({"timeSeries": [{"points": [{"interval": {"endTime": at}, "value": {"int64Value": "3"}}]}]})
        return 200, json.dumps({"entries": [{"timestamp": at, "severity": "INFO", "textPayload": "hola"}]})


@mock_aws
class OAuthTest(unittest.TestCase):
    def setUp(self):
        keys = {"region_name": "us-east-2", "aws_access_key_id": "testing", "aws_secret_access_key": "testing"}
        self.dynamo, self.secrets = boto3.client("dynamodb", **keys), boto3.client("secretsmanager", **keys)
        for name, names in (("app", ("pk", "sk")), ("cache", ("pk",))):
            self.dynamo.create_table(
                TableName=name, BillingMode="PAY_PER_REQUEST",
                AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in names],
                KeySchema=[{"AttributeName": n, "KeyType": t} for n, t in zip(names, ("HASH", "RANGE"))])
        self.web, self.slept = FakeProviders(), []
        self.app = self.make_app()

    def make_app(self, dashboard_url="", project=""):
        clock = lambda: self.web.now   # noqa: E731
        providers = {name: OAuthAccounts(
            name, workspace="demo", client_id="id", client_secret="shh", base_url="https://api.example.com",
            states=connector.DynamoDBOAuthStateStore(self.dynamo, "cache", now_fn=clock), secrets=self.secrets,
            http=self.web, project=project, clock=clock, sleep=self.slept.append)
            for name, connector in (("supabase", supabase), ("firebase", firebase))}
        return App(MemoryStore(), KEY, Accounts("demo", DynamoConnectionStore(self.dynamo, "app"), providers), dashboard_url)

    def call(self, method, path, body=None, key=None, query=None):
        return self.app.handle(method, path, query or {}, json.dumps(body) if body is not None else None, key)

    def authorize(self, provider, **extra):
        status, link = self.call("POST", f"/connections/{provider}/start", key=KEY)
        self.assertEqual(status, 200)
        check("ConnectStart", link)
        sent = parse_qs(urlsplit(link["url"]).query)
        self.assertEqual(sent["redirect_uri"], [f"https://api.example.com/connections/{provider}/callback"])
        return self.call("GET", f"/connections/{provider}/callback", query={"state": sent["state"][0], "code": "c", **extra})

    def connect_both(self):
        for provider in ("supabase", "firebase"):
            status, result = self.authorize(provider)
            self.assertEqual(status, 200, result)
        return {c["provider"]: c for c in self.call("GET", "/connections", key=KEY)[1]}

    def test_both_providers_answer_together_and_follow_the_contract(self):
        connections = self.connect_both()
        check("Connection", list(connections.values()), many=True)
        self.assertNotIn("fb-project", json.dumps([c for c in connections.values() if "externalAccountId" in c]))
        services = self.call("GET", "/services", key=KEY)[1]
        check("Service", services, many=True)
        self.assertEqual({s["provider"] for s in services}, {"supabase", "firebase"})
        refs = []
        for service in services:
            metrics = self.call("GET", f"/services/{service['id']}/metrics", key=KEY)[1] if service["key"] != "supabase/api" else []
            check("MetricDescriptor", metrics, many=True)
            refs += [m["ref"] for m in metrics]
        # The browser asks with its own `to`, a moment before the API reads the value.
        asked = {"refs": refs, "from": (self.web.now - timedelta(hours=3)).isoformat(),
                 "to": (self.web.now - timedelta(seconds=2)).isoformat()}
        series = self.call("POST", "/metrics/query", asked, key=KEY)[1]
        check("Series", series, many=True)
        self.assertEqual([s["ref"] for s in series], refs)
        self.assertEqual({s["points"][0]["v"] for s in series}, {7.0, 3.0})
        logs = self.call("GET", "/logs", key=KEY)[1]
        check("LogEntry", logs, many=True)
        self.assertEqual({e["service"].split("/")[0] for e in logs}, {"supabase", "firebase"})
        self.assertNotIn("abc", json.dumps(logs))
        self.assertEqual({e["service"] for e in self.call("GET", "/logs", key=KEY, query={"service": "supabase/database"})[1]},
                         {"supabase/database"})
        self.assertEqual(self.call("GET", "/logs", key=KEY, query={"service": "AWS/Lambda"}), (200, []))

    def test_tokens_stay_out_of_the_table_and_go_when_disconnected(self):
        connections = self.connect_both()
        self.assertNotIn("access-", json.dumps(self.dynamo.scan(TableName="app")["Items"]))
        self.assertEqual(len(self.secrets.list_secrets()["SecretList"]), 2)
        self.assertEqual(self.call("DELETE", f"/connections/{connections['supabase']['id']}", key=KEY)[0], 204)
        self.assertEqual(len(self.secrets.list_secrets()["SecretList"]), 1)
        self.assertEqual({s["provider"] for s in self.call("GET", "/services", key=KEY)[1]}, {"firebase"})

    def test_connecting_again_keeps_the_id(self):
        before = self.connect_both()
        self.assertEqual(self.connect_both(), before)   # rules and pinned metrics point to the id
        self.assertEqual(len(self.secrets.list_secrets()["SecretList"]), 2)
        self.assertEqual(self.call("GET", "/services", key=KEY)[0], 200)

    def test_one_account_that_fails_is_shown_and_does_not_hide_the_other(self):
        self.connect_both()
        self.web.down = {"supabase"}
        with self.assertLogs(level="WARNING"):
            services = self.call("GET", "/services", key=KEY)[1]
        self.assertEqual({s["provider"] for s in services}, {"firebase"})
        status = {c["provider"]: c["status"] for c in self.call("GET", "/connections", key=KEY)[1]}
        self.assertEqual(status, {"supabase": "error", "firebase": "connected"})
        self.web.down = {"supabase", "firebase"}
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.call("GET", "/services", key=KEY)[1]["code"], "rate_limited")
        self.web.down = set()
        self.assertEqual({s["provider"] for s in self.call("GET", "/services", key=KEY)[1]}, {"supabase", "firebase"})
        self.assertFalse(any("error" in c for c in self.call("GET", "/connections", key=KEY)[1]))

    def test_expired_tokens_are_renewed_once_even_by_two_lambdas(self):
        self.connect_both()
        other = self.make_app()
        self.assertEqual(other.handle("GET", "/services", {}, None, KEY)[0], 200)
        self.web.now += timedelta(hours=1)
        self.assertEqual(self.call("GET", "/services", key=KEY)[0], 200)
        self.assertEqual(self.web.grants, 4)   # two connections and two renewals
        self.assertEqual(other.handle("GET", "/services", {}, None, KEY)[0], 200)   # its copy was old: reads the new one
        self.assertEqual((self.web.grants, self.slept), (4, []))

    def test_a_renewal_lost_to_another_lambda_uses_its_tokens(self):
        self.authorize("supabase")
        self.web.now += timedelta(hours=1)
        real, name = self.web.request, self.secrets.list_secrets()["SecretList"][0]["Name"]

        def beaten(method, url, **kwargs):
            if "token" in url and not self.slept:
                tokens = json.loads(self.secrets.get_secret_value(SecretId=name)["SecretString"])
                self.web.access["supabase"] = "theirs"
                self.secrets.put_secret_value(SecretId=name, SecretString=json.dumps(
                    {**tokens, "access_token": "theirs", "updated_at": self.web.now.isoformat()}))
                return 400, "{}"
            return real(method, url, **kwargs)
        self.web.request = beaten
        self.assertEqual(self.call("GET", "/services", key=KEY)[0], 200)
        self.assertEqual(self.slept, [1])

    def test_a_revoked_access_asks_to_connect_again(self):
        self.authorize("supabase")
        self.web.now += timedelta(hours=1)
        self.web.refresh = {}
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.call("GET", "/services", key=KEY)[1]["code"], "unauthorized")
        self.assertIn("Vuelve a conectarla", self.call("GET", "/connections", key=KEY)[1][0]["error"])
        self.assertEqual(self.authorize("supabase")[0], 200)
        self.assertEqual(self.call("GET", "/services", key=KEY)[0], 200)

    def test_several_projects_are_never_guessed(self):
        for provider, projects in (("supabase", ["a", "b"]), ("firebase", ["a", "b"])):
            self.web.projects[provider] = projects
            with self.assertLogs(level="WARNING"):
                self.assertEqual(self.authorize(provider)[1]["code"], "several_projects")
        self.assertEqual(self.secrets.list_secrets()["SecretList"], [])
        self.app = self.make_app(project="b")
        self.assertEqual(self.authorize("firebase")[0], 200)
        self.assertEqual(self.call("GET", "/connections", key=KEY)[1][0]["name"], "b")

    def test_bad_callbacks_connect_nothing(self):
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.authorize("supabase", error="access_denied")[1]["code"], "access_denied")
            for query in ({}, {"state": "made-up", "code": "c"}):
                self.assertEqual(self.call("GET", "/connections/supabase/callback", query=query)[1]["code"], "invalid_state")
        self.assertEqual(self.call("GET", "/connections/aws/callback")[0], 404)
        self.assertEqual(self.call("POST", "/connections/firebase/start")[0], 401)
        self.assertEqual(self.call("GET", "/services")[1][0]["provenance"]["origin"], "demo")

    def test_unavailable_oauth_secret_returns_retryable_service_error_on_callback(self):
        def unavailable():
            raise OAuthClientSecretError("supabase", "ThrottlingException")

        provider = OAuthAccounts(
            "supabase", workspace="demo", client_id="id", client_secret="", base_url="https://api.example.com",
            states=None, secrets=self.secrets, http=self.web, client_secret_loader=unavailable,
        )
        app = App(MemoryStore(), KEY, Accounts("demo", DynamoConnectionStore(self.dynamo, "app"),
                                               {"supabase": provider}))

        status, body = app.handle("GET", "/connections/supabase/callback",
                                  {"state": "state", "code": "code"}, None, None)

        self.assertEqual(status, 503)
        self.assertEqual(body["code"], "provider_unavailable")

    def test_oauth_start_reports_transient_secret_failure_and_retries(self):
        attempts = ["failed", "recovered"]

        def load_secret():
            result = attempts.pop(0)
            if result == "failed":
                raise OAuthClientSecretError("supabase", "ThrottlingException")
            return "recovered-secret"

        provider = OAuthAccounts(
            "supabase", workspace="demo", client_id="id", client_secret="", base_url="https://api.example.com",
            states=supabase.DynamoDBOAuthStateStore(self.dynamo, "cache"), secrets=self.secrets, http=self.web,
            client_secret_loader=load_secret,
        )
        app = App(MemoryStore(), KEY, Accounts("demo", DynamoConnectionStore(self.dynamo, "app"),
                                               {"supabase": provider}))

        status, body = app.handle("POST", "/connections/supabase/start", {}, None, KEY)
        self.assertEqual(status, 503)
        self.assertEqual(body["code"], "provider_unavailable")

        status, body = app.handle("POST", "/connections/supabase/start", {}, None, KEY)
        self.assertEqual(status, 200)
        self.assertIn("url", body)

    def test_refresh_preserves_typed_secret_failure(self):
        def unavailable():
            raise OAuthClientSecretError("supabase", "ThrottlingException")

        provider = OAuthAccounts(
            "supabase", workspace="demo", client_id="id", client_secret="", base_url="https://api.example.com",
            states=None, secrets=self.secrets, http=self.web, client_secret_loader=unavailable,
        )

        with self.assertRaises(OAuthClientSecretError) as caught:
            provider._refresh("sb-1")

        self.assertEqual(caught.exception.code, "client_secret_unavailable")

    def test_provider_read_returns_retryable_status_for_secret_dependency_failure(self):
        class Provider:
            def __init__(self, error):
                self._error = error

            @property
            def can_connect(self):
                return True

            def services(self, connection):
                raise self._error

        store = DynamoConnectionStore(self.dynamo, "app")
        cases = (("ThrottlingException", "client_secret_unavailable"), ("AccessDeniedException", "not_configured"))

        for index, (reason, code) in enumerate(cases):
            with self.subTest(reason=reason):
                connection_id = f"sb-{index}"
                store.save("demo", {"id": connection_id, "provider": "supabase", "status": "connected"})
                provider = Provider(OAuthClientSecretError("supabase", reason))
                app = App(MemoryStore(), KEY, Accounts("demo", store, {"supabase": provider}))

                status, body = app.handle("GET", "/services", {}, None, KEY)

                self.assertEqual(status, 503)
                self.assertEqual(body["code"], code)

    def test_the_person_returns_to_the_dashboard(self):
        self.app = self.make_app("https://demo.example.com/")
        self.assertEqual(self.authorize("supabase"), (302, "https://demo.example.com/#/conectar?resultado=connected"))
        with self.assertLogs(level="WARNING"):
            answer = respond(self.app, {"rawPath": "/connections/supabase/callback",
                                        "requestContext": {"http": {"method": "GET"}}})
        self.assertEqual(answer, {"statusCode": 302, "headers": {
            "location": "https://demo.example.com/#/conectar?resultado=invalid_state"}})


if __name__ == "__main__":
    unittest.main()
