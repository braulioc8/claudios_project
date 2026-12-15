"""Lambda entry point: API Gateway HTTP API (payload 2.0) in, App out."""
from __future__ import annotations

import base64
import functools
import json
import logging
import os
from functools import partial
from typing import Any, Mapping
from urllib.parse import unquote

from botocore.config import Config
from backend.connectors import firebase, supabase
from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import DynamoDBCostCache
from backend.functions.chaos.simulator import DynamoSimulationCooldown, start_simulation
from backend.functions.copilot.assistant import Assistant, DailyQuota

from .accounts import Accounts
from .aws import AwsAccounts
from .connections import DynamoConnectionStore
from .app import App
from .oauth import Http, OAuthAccounts
from .oauth_settings import load_oauth_client_secret
from .store import DynamoStore

log = logging.getLogger(__name__)


def _lambda_invoke_config(scenario: str):
    """Bound probe calls to the API budget and never retry an ambiguous invoke."""
    read_timeout = 8 if scenario == "lambda-latency" else 2.25
    return Config(connect_timeout=1, read_timeout=read_timeout, retries={"total_max_attempts": 1})


def _simulation_dynamo_config():
    """Keep the cooldown claim inside the public API's response budget."""
    return Config(connect_timeout=1, read_timeout=2, retries={"total_max_attempts": 1})


def _aws_client_config(service: str = "default") -> Config:
    """Bound provider calls; Lambda.Invoke may take five seconds plus runtime overhead."""
    read_timeout = 10 if service == "lambda" else 5
    return Config(connect_timeout=2, read_timeout=read_timeout, retries={"total_max_attempts": 1})


def _bedrock_client_config() -> Config:
    return Config(connect_timeout=3, read_timeout=8, retries={"total_max_attempts": 1})


def _store_client_config() -> Config:
    """Allow one retry for normal DynamoDB reads/writes after transient failures."""
    return Config(connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 2, "mode": "standard"})


def _quota_client_config() -> Config:
    """Keep quota increments single-attempt so retries cannot consume twice."""
    return Config(connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 1})


@functools.cache
def _app(base_url: str) -> App:
    import boto3

    table, workspace = os.environ["TABLE_NAME"], os.environ["WORKSPACE"]
    dynamo = boto3.client("dynamodb", config=_store_client_config())

    def client(service: str, region: str | None = None, credentials: Mapping[str, Any] | None = None) -> Any:
        keys = {"aws_access_key_id": credentials["AccessKeyId"], "aws_secret_access_key": credentials["SecretAccessKey"],
                "aws_session_token": credentials["SessionToken"]} if credentials else {}
        return boto3.client(service, region_name=region, config=_aws_client_config(service), **keys)

    template = os.environ.get("CONNECT_TEMPLATE_URL")
    cache, connections = os.environ["CACHE_TABLE_NAME"], DynamoConnectionStore(dynamo, table)
    providers: dict[str, Any] = {"aws": AwsAccounts(
        workspace=workspace, store=connections, client=client, cost_cache=DynamoDBCostCache(dynamo, cache),
        connect=AwsConnectConfig(os.environ["AWS_REGION"], template, os.environ["PRINCIPAL_ARN"]) if template else None)}
    secrets_client = None
    for name, connector in (("supabase", supabase), ("firebase", firebase)):
        settings = {key: os.environ.get(f"{name}_{key}".upper(), "") for key in ("client_id", "client_secret", "project")}
        secret_arn = os.environ.get(f"{name.upper()}_CLIENT_SECRET_ARN", "").strip()
        has_config = bool(settings["client_id"] or settings["client_secret"] or secret_arn)
        if has_config and not settings["client_id"]:
            log.error("OAuth provider configuration is incomplete", extra={"provider": name, "reason": "client_id_missing"})
            continue
        if settings["client_id"]:
            if secrets_client is None:
                secrets_client = boto3.client("secretsmanager", config=_aws_client_config("secretsmanager"))
            secret_loader = (partial(load_oauth_client_secret, name, environ=os.environ,
                                     secrets_client=secrets_client) if secret_arn else None)
            if not settings["client_secret"] and secret_loader is None:
                log.error("OAuth provider configuration is incomplete",
                          extra={"provider": name, "reason": "client_secret_missing"})
            if secret_loader is not None:
                settings["client_secret"] = ""
            providers[name] = OAuthAccounts(
                name, workspace=workspace, base_url=base_url, http=Http(), secrets=secrets_client,
                states=connector.DynamoDBOAuthStateStore(dynamo, cache),
                client_secret_loader=secret_loader, **settings)
    probe_function_arn = os.environ.get("PROBE_FUNCTION_ARN", "")
    simulator = None
    if probe_function_arn:
        lambda_clients: dict[str, Any] = {}
        simulation_dynamo = boto3.client("dynamodb", config=_simulation_dynamo_config())
        cooldown = DynamoSimulationCooldown(simulation_dynamo, table, workspace)

        def simulate(scenario: str, caller_function_arn: str | None) -> dict[str, str]:
            lambda_client = lambda_clients.get(scenario)
            if lambda_client is None:
                lambda_client = boto3.client("lambda", region_name=os.environ["AWS_REGION"],
                                             config=_lambda_invoke_config(scenario))
                lambda_clients[scenario] = lambda_client
            return start_simulation(
                scenario,
                lambda_client=lambda_client,
                probe_function_arn=probe_function_arn,
                caller_function_arn=caller_function_arn,
                cooldown=cooldown,
            )

        simulator = simulate
    # One attempt and a short wait: the person is waiting, and API Gateway gives up at 30 s.
    questions = int(os.environ["COPILOT_DAILY_QUESTIONS"])
    if questions:
        bedrock = boto3.client("bedrock-runtime", config=_bedrock_client_config())
        quota_dynamo = boto3.client("dynamodb", config=_quota_client_config())
        copilot = Assistant(bedrock, os.environ["COPILOT_MODEL"], DailyQuota(quota_dynamo, cache, questions))
    else:
        copilot = None
    return App(DynamoStore(dynamo, table, workspace), os.environ["WRITE_KEY"],
               Accounts(workspace, connections, providers), os.environ.get("DASHBOARD_URL", ""),
               alert_email=os.environ.get("ALERT_EMAIL", ""), copilot=copilot, simulator=simulator,
               public_aws_connection_id=os.environ.get("PUBLIC_AWS_CONNECTION_ID", ""),
               public_connection_ids=os.environ.get("PUBLIC_CONNECTION_IDS", ""))


def respond(app: App, event: dict[str, Any], context: Any | None = None) -> dict[str, Any]:
    method = event["requestContext"]["http"]["method"]
    body = event.get("body")
    try:
        if body and event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8", "replace")
        status, result = app.handle(method, unquote(event["rawPath"]), event.get("queryStringParameters") or {}, body,
                                    (event.get("headers") or {}).get("x-claudios-key"),
                                    getattr(context, "invoked_function_arn", None))
    except Exception:
        log.exception("unhandled error in %s", method)
        status, result = 500, {"code": "internal_error", "message": "Algo falló de nuestro lado. Intenta de nuevo."}
    response: dict[str, Any] = {"statusCode": status, "headers": {"content-type": "application/json; charset=utf-8"}}
    if status == 302:
        response["headers"] = {"location": result}
    elif result is not None:
        response["body"] = json.dumps(result, ensure_ascii=False)
    return response


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    # The address comes with each request: in the template, the function and its API would depend on each other.
    return respond(_app(f"https://{event['requestContext']['domainName']}"), event, context)
