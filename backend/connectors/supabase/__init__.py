"""Supabase connector package (OAuth PKCE, Management API metrics/logs, estimated costs)."""

from backend.connectors.supabase.auth import (
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
    SecretsManagerTokenStore,
    SupabaseAuthError,
    SupabaseOAuthConfig,
    handle_callback,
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
    "InMemoryOAuthStateStore",
    "InMemoryTokenSecretStore",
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
    "start_connect",
]
