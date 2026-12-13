"""Supabase connector package (OAuth PKCE, Management API metrics/logs, estimated costs)."""

from backend.connectors.supabase.auth import (
    DynamoDBOAuthStateStore,
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
    REQUIRED_OAUTH_SCOPES,
    SecretsManagerTokenStore,
    SupabaseAuthError,
    SupabaseOAuthConfig,
    handle_callback,
    refresh_access_token,
    start_connect,
)
from backend.connectors.supabase.connector import (
    SupabaseApiError,
    costs,
    discover,
    list_service_metrics,
    logs,
    parse_prometheus_text,
    query,
)

__all__ = [
    "DynamoDBOAuthStateStore",
    "InMemoryOAuthStateStore",
    "InMemoryTokenSecretStore",
    "REQUIRED_OAUTH_SCOPES",
    "SecretsManagerTokenStore",
    "SupabaseApiError",
    "SupabaseAuthError",
    "SupabaseOAuthConfig",
    "costs",
    "discover",
    "handle_callback",
    "list_service_metrics",
    "logs",
    "parse_prometheus_text",
    "query",
    "refresh_access_token",
    "start_connect",
]
