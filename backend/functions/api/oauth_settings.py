"""Load OAuth client secrets without placing deployed secrets in Lambda environment variables."""
from __future__ import annotations

from typing import Any, Mapping


class OAuthClientSecretError(RuntimeError):
    """Sanitized configuration failure with a safe provider error category."""

    _CONFIGURATION_REASONS = {
        "AccessDeniedException",
        "DecryptionFailure",
        "InvalidParameterException",
        "InvalidRequestException",
        "ResourceNotFoundException",
        "secret_not_configured",
        "secret_value_missing",
    }

    def __init__(self, provider: str, reason: str) -> None:
        self.provider = provider
        self.reason = reason
        self.code = "not_configured" if reason in self._CONFIGURATION_REASONS else "client_secret_unavailable"
        super().__init__(f"configured {provider} OAuth client secret is unavailable")


_SAFE_AWS_REASONS = {
    "AccessDeniedException",
    "DecryptionFailure",
    "InternalServiceError",
    "InvalidParameterException",
    "InvalidRequestException",
    "ResourceNotFoundException",
    "ThrottlingException",
}


def _safe_reason(error: Exception) -> str:
    response = getattr(error, "response", None)
    details = response.get("Error") if isinstance(response, Mapping) else None
    code = details.get("Code") if isinstance(details, Mapping) else None
    return code if code in _SAFE_AWS_REASONS else "provider_error"


def load_oauth_client_secret(provider: str, *, environ: Mapping[str, str], secrets_client: Any) -> str:
    """Load a configured provider secret from Secrets Manager, with local-env fallback for development.

    Deployed Supabase and Firebase functions receive only their provider-specific
    ``*_CLIENT_SECRET_ARN``. The plain ``*_CLIENT_SECRET`` environment variable remains
    available for local development.
    Provider and AWS errors are deliberately sanitized so SDK details never escape to logs or HTTP.
    """
    prefix = provider.upper()
    secret_arn = environ.get(f"{prefix}_CLIENT_SECRET_ARN", "").strip()
    if not secret_arn:
        return environ.get(f"{prefix}_CLIENT_SECRET", "")

    try:
        response = secrets_client.get_secret_value(SecretId=secret_arn)
    except Exception as error:
        raise OAuthClientSecretError(provider, _safe_reason(error)) from None

    secret = response.get("SecretString") if isinstance(response, Mapping) else None
    if not isinstance(secret, str) or not secret:
        raise OAuthClientSecretError(provider, "secret_value_missing")
    return secret
