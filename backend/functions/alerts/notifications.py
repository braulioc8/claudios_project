"""At-least-once SNS dispatch for persisted alert transitions."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import math
import re
from typing import Any, Mapping, Protocol

MAX_SUBSCRIPTION_PAGES = 10


class OutboxStore(Protocol):
    def pending_notifications_for(self, scope: str, *, now_epoch: int,
                                  limit: int = 25) -> list[dict[str, Any]]: ...

    def claim_notification(self, scope: str, sk: str, *, now_epoch: int,
                            lease_seconds: int = 120) -> dict[str, Any] | None: ...

    def mark_notification(self, claim: Mapping[str, Any], *, status: str,
                          now_epoch: int) -> None: ...

    def retry_notification(self, claim: Mapping[str, Any], *, now_epoch: int,
                           error_code: str) -> int: ...


def _error_code(error: Exception) -> str:
    response = getattr(error, "response", None)
    code = response.get("Error", {}).get("Code") if isinstance(response, Mapping) else None
    return code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", code) else "publish_failed"


def _valid_event(event: Any) -> bool:
    if not isinstance(event, Mapping):
        return False
    if (not isinstance(event.get("id"), str) or not event.get("id")
            or not isinstance(event.get("ruleId"), str) or not event.get("ruleId")
            or event.get("state") not in ("firing", "resolved")
            or not isinstance(event.get("message"), str)):
        return False
    for name in ("value", "threshold"):
        value = event.get(name)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        try:
            if not math.isfinite(value):
                return False
        except OverflowError:
            return False
    try:
        at = event.get("at")
        parsed = datetime.fromisoformat(at.replace("Z", "+00:00")) if isinstance(at, str) else None
        return parsed is not None and parsed.tzinfo is not None and parsed.utcoffset() is not None
    except (ValueError, TypeError):
        return False


def _subscription_status(sns: Any, topic_arn: str, recipients: list[str]) -> str:
    requested = {value.strip().casefold() for value in recipients if isinstance(value, str) and value.strip()}
    if not requested:
        return "missing"
    request: dict[str, Any] = {"TopicArn": topic_arn}
    confirmed: set[str] = set()
    pending: set[str] = set()
    seen_tokens: set[str] = set()
    for _ in range(MAX_SUBSCRIPTION_PAGES):
        response = sns.list_subscriptions_by_topic(**request)
        for item in response.get("Subscriptions", []):
            endpoint = item.get("Endpoint")
            arn = item.get("SubscriptionArn")
            if item.get("Protocol") != "email" or not isinstance(endpoint, str) or not isinstance(arn, str):
                return "mismatch"
            if arn == "PendingConfirmation":
                pending.add(endpoint.strip().casefold())
            else:
                confirmed.add(endpoint.strip().casefold())
        token = response.get("NextToken")
        if not token:
            break
        if not isinstance(token, str) or token in seen_tokens:
            return "unverifiable"
        seen_tokens.add(token)
        request["NextToken"] = token
    else:
        return "unverifiable"
    subscribed = confirmed | pending
    if not subscribed or not subscribed.issubset(requested) or not requested.issubset(subscribed):
        return "missing" if not subscribed else "mismatch"
    if pending:
        return "pending"
    return "confirmed" if confirmed == requested else "mismatch"


def dispatch_notifications(store: OutboxStore, sns: Any, *, scope: str, topic_arn: str,
                           at: datetime | None = None,
                           limit: int = 25, logger: logging.Logger | None = None) -> dict[str, int]:
    """Send eligible outbox records, retrying failures with exponential backoff.

    Every confirmed email subscription on this stack topic must match the rule's
    `notify` set, preventing a topic fan-out from leaking an event to another rule's
    recipients. Demo provenance is suppressed by design.
    """
    log = logger or logging.getLogger(__name__)
    moment = at or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("at must be timezone-aware")
    now_epoch = int(moment.astimezone(timezone.utc).timestamp())
    totals = {"sent": 0, "suppressed": 0, "deferred": 0, "failed": 0}
    subscription_cache: dict[tuple[str, ...], str] = {}
    try:
        pending = store.pending_notifications_for(scope, now_epoch=now_epoch, limit=limit)
    except Exception:
        log.error("alert outbox listing failed", extra={"scope": scope, "reason": "storage_error"})
        return {**totals, "failed": 1}

    for entry in pending:
        sk = entry.get("sk")
        if not isinstance(sk, str):
            totals["failed"] += 1
            log.error("alert outbox entry has no key", extra={"scope": scope})
            continue
        try:
            claim = store.claim_notification(scope, sk, now_epoch=now_epoch)
        except Exception:
            totals["failed"] += 1
            log.error("alert outbox claim failed", extra={"scope": scope, "reason": "storage_error"})
            continue
        if claim is None:
            continue

        payload = claim.get("payload")
        event = payload.get("event") if isinstance(payload, Mapping) else None
        if not _valid_event(event):
            totals["failed"] += 1
            try:
                delay = store.retry_notification(claim, now_epoch=now_epoch, error_code="invalid_outbox")
                log.error("alert outbox record is invalid",
                          extra={"scope": scope, "retryDelaySeconds": delay, "terminal": delay == 0})
            except Exception:
                log.error("alert outbox recovery failed", extra={"scope": scope, "reason": "storage_error"})
            continue

        origin = payload.get("origin")
        rule_id = event.get("ruleId")
        if origin == "demo":
            try:
                store.mark_notification(claim, status="suppressed", now_epoch=now_epoch)
                totals["suppressed"] += 1
                log.info("demo alert email suppressed", extra={"scope": scope, "ruleId": rule_id})
            except Exception:
                totals["failed"] += 1
                log.error("alert outbox suppression failed", extra={"scope": scope, "ruleId": rule_id,
                                                                    "reason": "storage_error"})
            continue
        if origin not in ("real", "estimated"):
            try:
                store.mark_notification(claim, status="suppressed", now_epoch=now_epoch)
                totals["suppressed"] += 1
                log.warning("alert provenance is invalid", extra={"scope": scope, "ruleId": rule_id})
            except Exception:
                totals["failed"] += 1
                log.error("alert outbox suppression failed", extra={"scope": scope, "ruleId": rule_id,
                                                                    "reason": "storage_error"})
            continue

        addresses = payload.get("notify", [])
        if addresses == []:
            try:
                store.mark_notification(claim, status="suppressed", now_epoch=now_epoch)
                totals["suppressed"] += 1
                log.info("alert email suppressed because no recipient is configured",
                         extra={"scope": scope, "ruleId": rule_id})
            except Exception:
                totals["failed"] += 1
                log.error("alert outbox suppression failed", extra={"scope": scope, "ruleId": rule_id,
                                                                    "reason": "storage_error"})
            continue
        if not isinstance(addresses, list) or not all(isinstance(value, str) for value in addresses):
            try:
                store.mark_notification(claim, status="suppressed", now_epoch=now_epoch)
                totals["suppressed"] += 1
                log.warning("alert recipients are invalid for this rule",
                            extra={"scope": scope, "ruleId": rule_id})
            except Exception:
                totals["failed"] += 1
                log.error("alert outbox suppression failed", extra={"scope": scope, "ruleId": rule_id,
                                                                    "reason": "storage_error"})
            continue

        try:
            address_key = tuple(sorted({value.strip().casefold() for value in addresses if value.strip()}))
            subscription = subscription_cache.get(address_key)
            if subscription is None:
                subscription = _subscription_status(sns, topic_arn, addresses)
                subscription_cache[address_key] = subscription
            if subscription == "pending":
                delay = store.retry_notification(claim, now_epoch=now_epoch,
                                                 error_code="recipient_unconfirmed")
                totals["deferred" if delay else "failed"] += 1
                log.warning("alert email subscription is awaiting confirmation",
                            extra={"scope": scope, "ruleId": rule_id, "retryDelaySeconds": delay,
                                   "terminal": delay == 0})
                continue
            if subscription == "unverifiable":
                delay = store.retry_notification(claim, now_epoch=now_epoch,
                                                 error_code="recipient_unverifiable")
                totals["deferred" if delay else "failed"] += 1
                log.warning("alert email subscriptions could not be verified",
                            extra={"scope": scope, "ruleId": rule_id, "retryDelaySeconds": delay,
                                   "terminal": delay == 0})
                continue
            if subscription != "confirmed":
                delay = store.retry_notification(claim, now_epoch=now_epoch,
                                                 error_code=f"recipient_{subscription}")
                totals["deferred" if delay else "failed"] += 1
                log.warning("alert recipients do not match confirmed topic subscriptions",
                            extra={"scope": scope, "ruleId": rule_id, "reason": subscription,
                                   "retryDelaySeconds": delay, "terminal": delay == 0})
                continue
            subject = "Claudios: alerta activa" if event.get("state") == "firing" else "Claudios: alerta resuelta"
            message = event["message"][:8000]
            response = sns.publish(TopicArn=topic_arn, Subject=subject, Message=message)
            if not isinstance(response, Mapping) or not response.get("MessageId"):
                raise RuntimeError("SNS returned no message id")
            store.mark_notification(claim, status="sent", now_epoch=now_epoch)
            totals["sent"] += 1
            log.info("alert email queued", extra={"scope": scope, "ruleId": rule_id,
                                                   "state": event.get("state")})
        except Exception as error:
            totals["failed"] += 1
            try:
                error_code = _error_code(error)
                delay = store.retry_notification(claim, now_epoch=now_epoch, error_code=error_code)
                log.error("alert email delivery failed",
                          extra={"scope": scope, "ruleId": rule_id, "errorCode": error_code,
                                 "retryDelaySeconds": delay, "terminal": delay == 0})
            except Exception:
                log.error("alert outbox retry could not be recorded",
                          extra={"scope": scope, "ruleId": rule_id, "reason": "storage_error"})
    return totals
