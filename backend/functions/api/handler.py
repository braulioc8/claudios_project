"""Lambda entry point: API Gateway HTTP API (payload 2.0) in, App out."""
from __future__ import annotations

import base64
import functools
import json
import logging
import os
from typing import Any, Mapping
from urllib.parse import unquote

from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import DynamoDBCostCache

from .app import App
from .aws import AwsAccounts
from .connections import DynamoConnectionStore
from .store import DynamoStore

log = logging.getLogger(__name__)


@functools.cache
def _app() -> App:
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
    aws = AwsAccounts(workspace=workspace, store=DynamoConnectionStore(dynamo, table), client=client,
                      cost_cache=DynamoDBCostCache(dynamo, os.environ["CACHE_TABLE_NAME"]),
                      connect=AwsConnectConfig(os.environ["AWS_REGION"], template, os.environ["PRINCIPAL_ARN"])
                      if template else None)
    return App(DynamoStore(dynamo, table, workspace), os.environ["WRITE_KEY"], aws)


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
    if result is not None:
        response["body"] = json.dumps(result, ensure_ascii=False)
    return response


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return respond(_app(), event)
