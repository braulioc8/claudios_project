"""Lambda entry point: API Gateway HTTP API (payload 2.0) in, App out."""
from __future__ import annotations

import base64
import functools
import json
import logging
import os
from typing import Any
from urllib.parse import unquote

from .app import App
from .providers import build_accounts
from .store import DynamoStore

log = logging.getLogger(__name__)


@functools.cache
def _app(base_url: str) -> App:
    import boto3

    table, workspace = os.environ["TABLE_NAME"], os.environ["WORKSPACE"]
    dynamo = boto3.client("dynamodb")
    return App(DynamoStore(dynamo, table, workspace), os.environ["WRITE_KEY"],
               build_accounts(boto3=boto3, dynamo=dynamo, workspace=workspace, table_name=table,
                              cache_table_name=os.environ["CACHE_TABLE_NAME"], base_url=base_url),
               os.environ.get("DASHBOARD_URL", ""), os.environ.get("ALERT_EMAIL", ""))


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
