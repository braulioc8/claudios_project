"""Lambda entry point: API Gateway HTTP API (payload 2.0) in, App out."""
from __future__ import annotations

import base64
import functools
import json
import logging
import os
from typing import Any, Mapping
from urllib.parse import unquote

from backend.connectors import firebase, supabase
from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import DynamoDBCostCache
from backend.functions.copilot.assistant import Assistant, DailyQuota

from .accounts import Accounts
from .app import App
from .aws import AwsAccounts
from .connections import DynamoConnectionStore
from .oauth import Http, OAuthAccounts
from .store import DynamoStore

log = logging.getLogger(__name__)


@functools.cache
def _app(base_url: str) -> App:
    import boto3
    from botocore.config import Config

    table, workspace = os.environ["TABLE_NAME"], os.environ["WORKSPACE"]
    dynamo = boto3.client("dynamodb")
    config = Config(connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 2})

    def client(service: str, region: str | None = None, credentials: Mapping[str, Any] | None = None) -> Any:
        keys = {"aws_access_key_id": credentials["AccessKeyId"], "aws_secret_access_key": credentials["SecretAccessKey"],
                "aws_session_token": credentials["SessionToken"]} if credentials else {}
        return boto3.client(service, region_name=region, config=config, **keys)

    template = os.environ.get("CONNECT_TEMPLATE_URL")
    cache, connections = os.environ["CACHE_TABLE_NAME"], DynamoConnectionStore(dynamo, table)
    providers: dict[str, Any] = {"aws": AwsAccounts(
        workspace=workspace, store=connections, client=client, cost_cache=DynamoDBCostCache(dynamo, cache),
        connect=AwsConnectConfig(os.environ["AWS_REGION"], template, os.environ["PRINCIPAL_ARN"]) if template else None)}
    for name, connector in (("supabase", supabase), ("firebase", firebase)):
        settings = {key: os.environ.get(f"{name}_{key}".upper(), "") for key in ("client_id", "client_secret", "project")}
        if settings["client_id"] and settings["client_secret"]:
            providers[name] = OAuthAccounts(
                name, workspace=workspace, base_url=base_url, http=Http(), secrets=boto3.client("secretsmanager"),
                states=connector.DynamoDBOAuthStateStore(dynamo, cache), **settings)
    # One attempt and a short wait: the person is waiting, and API Gateway gives up at 30 s.
    questions = int(os.environ["COPILOT_DAILY_QUESTIONS"])
    bedrock = boto3.client("bedrock-runtime", config=Config(connect_timeout=3, read_timeout=8,
                                                             retries={"total_max_attempts": 1}))
    copilot = Assistant(bedrock, os.environ["COPILOT_MODEL"], DailyQuota(dynamo, cache, questions)) if questions else None
    return App(DynamoStore(dynamo, table, workspace), os.environ["WRITE_KEY"],
               Accounts(workspace, connections, providers), os.environ.get("DASHBOARD_URL", ""), copilot)


def respond(app: App, event: dict[str, Any]) -> dict[str, Any]:
    method = event["requestContext"]["http"]["method"]
    body = event.get("body")
    try:
        if body and event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8", "replace")
        status, result = app.handle(method, unquote(event["rawPath"]), event.get("queryStringParameters") or {}, body,
                                    (event.get("headers") or {}).get("x-claudios-key"))
    except Exception:
        log.exception("unhandled error in %s", method)
        status, result = 500, {"code": "internal_error", "message": "Algo falló de nuestro lado. Intenta de nuevo."}
    response: dict[str, Any] = {"statusCode": status, "headers": {"content-type": "application/json; charset=utf-8"}}
    if status == 302:
        response["headers"] = {"location": result}
    elif result is not None:
        response["body"] = json.dumps(result, ensure_ascii=False)
    return response


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    # The address comes with each request: in the template, the function and its API would depend on each other.
    return respond(_app(f"https://{event['requestContext']['domainName']}"), event)
