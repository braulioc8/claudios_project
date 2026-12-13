"""Create an AWS connection using an injected pending-connection store and STS.

The host application must authenticate the workspace and implement the store's
atomic, expiry-aware operations. No credential is written or logged here.
"""
from dataclasses import dataclass
import re
import json
import hashlib
import secrets
from typing import Any, Mapping, Protocol
from urllib.parse import urlencode, urlsplit


_ROLE_ARN = re.compile(r"^arn:(aws):iam::([0-9]{12}):role/[A-Za-z0-9+=,.@_/-]+$")
_PRINCIPAL_ARN = re.compile(r"^arn:(aws):iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]+$")
_READ_ACTIONS = (
    "cloudwatch:ListMetrics", "cloudwatch:GetMetricData", "cloudwatch:DescribeAlarms",
    "cloudwatch:DescribeAlarmsForMetric", "logs:DescribeLogGroups", "logs:FilterLogEvents",
    "logs:StartQuery", "logs:GetQueryResults", "ce:GetCostAndUsage",
    "ce:GetCostForecast", "iam:ListAccountAliases",
)
_SESSION_POLICY = json.dumps({"Version": "2012-10-17", "Statement": [
    {"Effect": "Allow", "Action": _READ_ACTIONS, "Resource": "*"},
    {"Effect": "Deny", "NotAction": _READ_ACTIONS, "Resource": "*"}
]}, separators=(",", ":"))
_REGION = re.compile(r"^[a-z]{2}(?:-gov)?-[a-z]+-\d+$")


class AwsConnectionError(RuntimeError):
    """A sanitized STS failure, suitable for mapping to an API error."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(f"AWS connection failed: {code}")


@dataclass(frozen=True)
class AwsConnectConfig:
    region: str
    template_url: str
    principal_arn: str


class ConnectionStore(Protocol):
    def create_pending(self, workspace: str, external_id: str) -> None:
        """Store a unique expiring external ID scoped to an authenticated workspace."""
        ...

    def resolve(self, workspace: str, external_id: str, role_arn: str) -> Mapping[str, Any] | None:
        """Return an existing connection for the same role, or None for an unexpired pending ID.

        Reject unknown, expired, cross-workspace, and role-mismatched IDs.
        """
        ...

    def get_private_binding(self, workspace: str, connection_id: str) -> tuple[str, str]:
        """Return private role ARN and external ID for an authorized connection."""
        ...

    def complete(self, workspace: str, external_id: str, role_arn: str,
                 connection: Mapping[str, Any]) -> Mapping[str, Any]:
        """Atomically persist connection and privately retain role ARN and external ID.

        Reject different roles/workspaces; concurrent retries for the same request
        return the previously saved connection. Never persist STS credentials.
        """
        ...


class StsClient(Protocol):
    def assume_role(self, **kwargs: Any) -> Mapping[str, Any]: ...


def _sts_failure(exc: Exception) -> AwsConnectionError:
    details = getattr(exc, "response", {})
    error = details.get("Error", {}) if isinstance(details, dict) else {}
    code = error.get("Code") if isinstance(error, dict) else None
    if code in ("AccessDenied", "AccessDeniedException"):
        category = "access_denied"
    elif code in ("Throttling", "ThrottlingException", "TooManyRequestsException", "RequestLimitExceeded"):
        category = "throttled"
    else:
        category = "unavailable"
    return AwsConnectionError(category)


def _require_external_id(*, client: StsClient, role_arn: str, external_id: str) -> None:
    """Reject roles assumable without the exact server-issued external ID.

    STS cannot reveal the trust policy. These probes enforce the AWS-recommended
    negative check before storing a customer role ARN, without retaining their
    temporary credentials if a permissive role accepts one of them.
    """
    other_id = secrets.token_urlsafe(32)
    while other_id == external_id:
        other_id = secrets.token_urlsafe(32)
    base = {"RoleArn": role_arn, "RoleSessionName": "claudios-readonly",
            "DurationSeconds": 3600, "Policy": _SESSION_POLICY}
    for extra in ({}, {"ExternalId": other_id}):
        try:
            client.assume_role(**base, **extra)
        except Exception as exc:
            failure = _sts_failure(exc)
            if failure.code == "access_denied":
                continue
            raise failure from None
        raise AwsConnectionError("external_id_not_enforced")


def _validate_config(config: AwsConnectConfig) -> None:
    principal = _PRINCIPAL_ARN.fullmatch(config.principal_arn)
    if not principal or not _REGION.fullmatch(config.region):
        raise ValueError("invalid AWS connection configuration")
    parsed = urlsplit(config.template_url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port is not None
            or parsed.fragment or parsed.path in ("", "/") or not
            re.fullmatch(r"(?:s3(?:[.-][a-z0-9-]+)?|[a-z0-9][a-z0-9.-]*\.s3(?:[.-][a-z0-9-]+)?)\.amazonaws\.com", host)):
        raise ValueError("template URL must point to an S3 object over HTTPS")
    if config.region.startswith(("cn-", "us-gov-")):
        raise ValueError("unsupported AWS partition")


def start_connect(*, workspace: str, config: AwsConnectConfig, store: ConnectionStore) -> dict[str, str]:
    """Start a connection after the caller has authenticated its workspace."""
    if not workspace:
        raise ValueError("authenticated workspace required")
    _validate_config(config)
    external_id = secrets.token_urlsafe(32)
    stack_name = "claudios-readonly-" + hashlib.sha256(external_id.encode()).hexdigest()[:16]
    params = urlencode({"templateURL": config.template_url, "stackName": stack_name,
                        "param_ExternalId": external_id, "param_ClaudiosPrincipalArn": config.principal_arn})
    url = (f"https://{config.region}.console.aws.amazon.com/cloudformation/home?"
           f"region={config.region}#/stacks/create/review?{params}")
    store.create_pending(workspace, external_id)
    return {"kind": "cloudformation", "url": url, "externalId": external_id}


def assume_role(*, client: StsClient, role_arn: str, external_id: str) -> Mapping[str, Any]:
    """Obtain temporary credentials for an internal AWS adapter; never serialize them."""
    if not _ROLE_ARN.fullmatch(role_arn) or not re.fullmatch(r"[A-Za-z0-9+=,.@:/_-]{32,1224}", external_id):
        raise ValueError("invalid role ARN or external ID")
    try:
        response = client.assume_role(RoleArn=role_arn, RoleSessionName="claudios-readonly",
                                      ExternalId=external_id, DurationSeconds=3600, Policy=_SESSION_POLICY)
    except Exception as exc:
        raise _sts_failure(exc) from None
    credentials = response.get("Credentials") if isinstance(response, Mapping) else None
    if not isinstance(credentials, Mapping) or not all(
            credentials.get(key) for key in ("AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration")):
        raise ValueError("STS returned incomplete credentials")
    return credentials


def register_connection(*, workspace: str, request: Mapping[str, Any], store: ConnectionStore,
                        client: StsClient, connection_id: str) -> dict[str, Any]:
    """Validate a server-issued pending ID and record a connection after STS succeeds."""
    if not workspace or not connection_id:
        raise ValueError("authenticated workspace and connection ID required")
    role_arn, external_id = request.get("roleArn"), request.get("externalId")
    if not isinstance(role_arn, str) or not isinstance(external_id, str):
        raise ValueError("invalid connection request")
    match = _ROLE_ARN.fullmatch(role_arn)
    if not match or not re.fullmatch(r"[A-Za-z0-9+=,.@:/_-]{32,1224}", external_id):
        raise ValueError("invalid connection request")
    name = request.get("name", "AWS")
    regions = request.get("regions", ["us-east-2"])
    if not isinstance(name, str) or not name.strip() or not isinstance(regions, list) or not regions or not all(isinstance(r, str) and _REGION.fullmatch(r) and not r.startswith(("cn-", "us-gov-")) for r in regions):
        raise ValueError("invalid connection name or regions")
    name = name.strip()
    regions = list(dict.fromkeys(regions))
    existing = store.resolve(workspace, external_id, role_arn)
    if existing is not None:
        if existing.get("name") != name or existing.get("regions") != regions:
            raise ValueError("retry differs from the original request")
        return dict(existing)
    _require_external_id(client=client, role_arn=role_arn, external_id=external_id)
    assume_role(client=client, role_arn=role_arn, external_id=external_id)
    connection = {"id": connection_id, "provider": "aws", "name": name,
                  "status": "connected", "regions": regions}
    saved = dict(store.complete(workspace, external_id, role_arn, connection))
    if saved.get("name") != name or saved.get("regions") != regions:
        raise ValueError("retry differs from the original request")
    return saved


def assume_connected(*, workspace: str, connection_id: str, store: ConnectionStore,
                     client: StsClient) -> Mapping[str, Any]:
    """Return credentials only to a trusted internal connector, never to the API."""
    if not workspace or not connection_id:
        raise ValueError("authenticated workspace and connection ID required")
    role_arn, external_id = store.get_private_binding(workspace, connection_id)
    return assume_role(client=client, role_arn=role_arn, external_id=external_id)
