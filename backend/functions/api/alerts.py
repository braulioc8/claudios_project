"""API projection for persisted alert transitions."""
from __future__ import annotations

from typing import Any, Mapping

from backend.shared.redaction import redact_message


def read_alerts(store: Any, query: Mapping[str, str], *, connected: bool,
                demo_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events = store.list("alert-event#")
    if not events:
        events = [] if connected else demo_events
    events.sort(key=lambda event: (event.get("at", ""), event.get("id", "")), reverse=True)
    state = query.get("state")
    return [
        {**event,
         "notificationStatus": event.get("notificationStatus")
         if event.get("notificationStatus") in ("pending", "sent", "failed", "suppressed") else "unknown",
         "message": redact_message(event["message"]) if isinstance(event.get("message"), str) else ""}
        for event in events if state is None or event.get("state") == state
    ]
