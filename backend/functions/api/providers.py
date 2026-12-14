"""Build the shared provider adapters used by API and scheduled alert Lambdas."""
from __future__ import annotations

import os
from typing import Any, Mapping

from backend.connectors import firebase, supabase
from backend.connectors.aws.auth import AwsConnectConfig
from backend.connectors.aws.costs import DynamoDBCostCache

from .accounts import Accounts
from .aws import AwsAccounts
from .connections import DynamoConnectionStore
from .oauth import Http, OAuthAccounts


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

    for name, connector in (("supabase", supabase), ("firebase", firebase)):
        prefix = name.upper()
        provider_settings = {key: settings.get(f"{prefix}_{key.upper()}", "")
                             for key in ("client_id", "client_secret", "project")}
        if provider_settings["client_id"] and provider_settings["client_secret"]:
            providers[name] = OAuthAccounts(
                name, workspace=workspace, base_url=base_url, http=Http(),
                secrets=boto3.client("secretsmanager"),
                states=connector.DynamoDBOAuthStateStore(dynamo, cache_table_name),
                **provider_settings,
            )
    return Accounts(workspace, connections, providers)
