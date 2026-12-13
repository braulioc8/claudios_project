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
from .store import DynamoStore

log = logging.getLogger(__name__)


@functools.cache
def _app() -> App:
    import boto3

    store = DynamoStore(boto3.client("dynamodb"), os.environ["TABLE_NAME"], os.environ["WORKSPACE"])
    return App(store, os.environ["WRITE_KEY"])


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
