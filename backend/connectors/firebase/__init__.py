"""Firebase connector package (Google OAuth PKCE, Cloud Monitoring, and Cloud Logging)."""

from backend.connectors.firebase.auth import (
    DynamoDBOAuthStateStore,
    FirebaseAuthError,
    GoogleOAuthConfig,
    InMemoryOAuthStateStore,
    InMemoryTokenSecretStore,
    REQUIRED_GOOGLE_SCOPES,
    SecretsManagerTokenStore,
    handle_callback,
    list_firebase_projects,
    mark_connection_error,
    refresh_access_token,
    start_connect,
)
from backend.connectors.firebase.connector import (
    FirebaseApiError,
    discover,
    list_service_metrics,
    logs,
    query,
)

__all__ = [
    "DynamoDBOAuthStateStore",
    "FirebaseApiError",
    "FirebaseAuthError",
    "GoogleOAuthConfig",
    "InMemoryOAuthStateStore",
    "InMemoryTokenSecretStore",
    "REQUIRED_GOOGLE_SCOPES",
    "SecretsManagerTokenStore",
    "discover",
    "handle_callback",
    "list_firebase_projects",
    "list_service_metrics",
    "logs",
    "mark_connection_error",
    "query",
    "refresh_access_token",
    "start_connect",
]
