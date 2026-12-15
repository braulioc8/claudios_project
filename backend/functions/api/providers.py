"""Build the shared provider adapters used by API and scheduled alert Lambdas."""
from __future__ import annotations

import logging
import os
from functools import partial
from typing import Any, Mapping

from backend.connectors import firebase, supabase
from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import DynamoDBCostCache

from .accounts import Accounts
from .aws import AwsAccounts
from .connections import DynamoConnectionStore
from .oauth import Http, OAuthAccounts
from .oauth_settings import load_oauth_client_secret

log = logging.getLogger(__name__)


def build_accounts(*, boto3: Any, dynamo: Any, workspace: str, table_name: str,
                   cache_table_name: str, base_url: str,
                   environ: Mapping[str, str] | None = None) -> Accounts:
    """Construct the same AssumeRole and OAuth-backed providers for each Lambda.

    Connected AWS roles trust the API execution role configured by the stack, so
    callers must use a Lambda execution role with that same principal ARN.
    """
    settings = os.environ if environ is None else environ
    from botocore.config import Config

    config = Config(connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 2})
    secrets_config = Config(connect_timeout=1, read_timeout=3, retries={"total_max_attempts": 1})

    def client(service: str, region: str | None = None,
               credentials: Mapping[str, Any] | None = None) -> Any:
        keys = ({"aws_access_key_id": credentials["AccessKeyId"],
                 "aws_secret_access_key": credentials["SecretAccessKey"],
                 "aws_session_token": credentials["SessionToken"]} if credentials else {})
        return boto3.client(service, region_name=region, config=config, **keys)

    connections = DynamoConnectionStore(dynamo, table_name)
    cache = DynamoDBCostCache(dynamo, cache_table_name)
    template = settings.get("CONNECT_TEMPLATE_URL")
    principal = settings.get("PRINCIPAL_ARN")
    connect = AwsConnectConfig(settings["AWS_REGION"], template, principal) if template else None
    providers: dict[str, Any] = {
        "aws": AwsAccounts(workspace=workspace, store=connections, client=client,
                            cost_cache=cache, connect=connect),
    }

    secrets_client = None
    for name, connector in (("supabase", supabase), ("firebase", firebase)):
        prefix = name.upper()
        provider_settings = {key: settings.get(f"{prefix}_{key.upper()}", "")
                             for key in ("client_id", "client_secret", "project")}
        secret_arn = settings.get(f"{prefix}_CLIENT_SECRET_ARN", "").strip()
        has_config = bool(provider_settings["client_id"] or provider_settings["client_secret"] or secret_arn)
        if has_config and not provider_settings["client_id"]:
            log.error("OAuth provider configuration is incomplete", extra={"provider": name, "reason": "client_id_missing"})
            continue
        if provider_settings["client_id"]:
            if secrets_client is None:
                secrets_client = boto3.client("secretsmanager", config=secrets_config)
            secret_loader = (partial(load_oauth_client_secret, name, environ=settings,
                                     secrets_client=secrets_client) if secret_arn else None)
            if not provider_settings["client_secret"] and secret_loader is None:
                log.error("OAuth provider configuration is incomplete",
                          extra={"provider": name, "reason": "client_secret_missing"})
            if secret_loader is not None:
                provider_settings["client_secret"] = ""
            providers[name] = OAuthAccounts(
                name, workspace=workspace, base_url=base_url, http=Http(),
                secrets=secrets_client,
                states=connector.DynamoDBOAuthStateStore(dynamo, cache_table_name),
                client_secret_loader=secret_loader,
                **provider_settings,
            )
    return Accounts(workspace, connections, providers)
