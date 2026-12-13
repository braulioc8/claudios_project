"""API projection for persisted alert transitions."""
from __future__ import annotations

from typing import Any, Mapping


def read_alerts(store: Any, query: Mapping[str, str], *, aws: Any = None,
                demo_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events = store.list("alert-event#")
    if not events:
        connected = aws.connections() if aws is not None else []
        events = [] if connected else demo_events
    events.sort(key=lambda event: (event.get("at", ""), event.get("id", "")), reverse=True)
    state = query.get("state")
    return [event for event in events if state is None or event.get("state") == state]
