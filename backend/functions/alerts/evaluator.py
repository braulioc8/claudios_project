"""Pure evaluation of metric rules against already aggregated series.

No AWS calls, clock reads or persistence happen here. A result is produced for
all rules, including those that cannot be evaluated. Event lifecycle and cost
rules are intentionally left to a subsequent integration.
"""

from datetime import datetime, timedelta, timezone
import math


def _time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def _ref(ref):
    return (ref["connectionId"], ref["service"], ref["metric"], ref["stat"],
            ref.get("region"), tuple(sorted(ref.get("dimensions", {}).items())))


def evaluate_rules(rules, series, *, at, point_timestamps):
    """Return one assessment per rule, with an explicit reason if unavailable.

    Only one already aggregated point matching the entire window is accepted.
    The caller specifies whether point timestamps mark the start or end of a
    period. Only a complete period ending in [at - window, at] is accepted.
    """
    now = _time(at)
    if point_timestamps not in ("start", "end"):
        raise ValueError("point_timestamps must be start or end")
    results = []
    for rule in rules:
        rule_id = rule.get("id")
        result = {"ruleId": rule_id}
        results.append(result)
        if not rule_id:
            result.update(status="unavailable", reason="missing_rule_id")
            continue
        if not isinstance(rule.get("enabled"), bool):
            result.update(status="unavailable", reason="invalid_enabled")
            continue
        if not rule["enabled"]:
            result.update(status="disabled")
            continue
        try:
            _evaluate_rule(rule, series, now, point_timestamps, result)
        except (KeyError, TypeError, ValueError, OverflowError):
            result.clear()
            result.update(ruleId=rule_id, status="unavailable", reason="invalid_input")
    return results


def _evaluate_rule(rule, series, now, point_timestamps, result):
    target = rule["target"]
    if target["kind"] != "metric":
        result.update(status="unavailable", reason="unsupported_target")
        return
    matches = [item for item in series if _ref(item["ref"]) == _ref(target["ref"])]
    if len(matches) != 1:
        result.update(status="unavailable", reason="missing_series" if not matches else "ambiguous_series")
        return
    item = matches[0]
    threshold = rule["threshold"]
    window = threshold["windowMinutes"]
    if window <= 0 or item["periodSeconds"] != window * 60:
        result.update(status="unavailable", reason="incompatible_period")
        return
    duration = timedelta(minutes=window)
    points = [(_time(p["t"]), p["v"]) for p in item["points"]]
    points = [(t, v) for t, v in points
              if now - duration <= (t + duration if point_timestamps == "start" else t) <= now]
    if not points:
        result.update(status="unavailable", reason="missing_recent_point")
        return
    latest = max(t for t, _ in points)
    values = [v for t, v in points if t == latest]
    if len(values) != 1 or not isinstance(values[0], (int, float)) or isinstance(values[0], bool) or not math.isfinite(values[0]):
        result.update(status="unavailable", reason="invalid_point")
        return
    value = values[0]
    limit = threshold["value"]
    if not isinstance(limit, (int, float)) or isinstance(limit, bool) or not math.isfinite(limit):
        result.update(status="unavailable", reason="invalid_threshold")
        return
    op = threshold["op"]
    if op not in ("gt", "lt"):
        result.update(status="unavailable", reason="unsupported_operator")
        return
    provenance = item["provenance"]
    if provenance["origin"] not in ("real", "estimated", "demo"):
        result.update(status="unavailable", reason="invalid_provenance")
        return
    _time(provenance["fetchedAt"])
    firing = value > limit if op == "gt" else value < limit
    result.update(status="firing" if firing else "ok", value=value,
                  pointAt=latest.isoformat().replace("+00:00", "Z"),
                  provenance=dict(provenance))


def build_events(rules, assessments, previous_states, *, at, scope=""):
    """Create events only on transitions; callers persist state and events atomically.

    previous_states maps (rule ID, origin) to 'firing' or 'ok'. An unknown prior state
    fires if the current assessment is firing but never emits a resolution.
    Unavailable and disabled assessments do not imply a state transition.
    """
    import hashlib
    import json

    event_time = _time(at).isoformat().replace("+00:00", "Z")
    rules_by_id = {rule["id"]: rule for rule in rules if rule.get("id")}
    if len(rules_by_id) != sum(bool(rule.get("id")) for rule in rules):
        raise ValueError("duplicate rule IDs")
    assessment_ids = [item["ruleId"] for item in assessments if item.get("ruleId")]
    if len(set(assessment_ids)) != len(assessment_ids):
        raise ValueError("duplicate assessment IDs")
    events = []
    for assessment in assessments:
        state = assessment["status"]
        rule_id = assessment["ruleId"]
        if state not in ("firing", "ok"):
            continue
        origin = assessment["provenance"]["origin"]
        previous = previous_states.get((rule_id, origin))
        if previous not in (None, "firing", "ok"):
            raise ValueError("invalid previous state")
        if state == "firing" and previous != "firing":
            event_state = "firing"
        elif state == "ok" and previous == "firing":
            event_state = "resolved"
        else:
            continue
        rule = rules_by_id[rule_id]
        origin_text = {"real": "real", "estimated": "estimado", "demo": "de demostración"}[origin]
        value = assessment["value"]
        limit = rule["threshold"]["value"]
        label = " ".join("".join(c if c.isprintable() else " " for c in rule["name"]).split())
        if event_state == "firing":
            message = f"La regla {label} cumplió su condición: valor {value}, umbral {limit} (dato {origin_text}). Revisa la métrica y sus registros."
        else:
            message = f"La regla {label} volvió a la normalidad: valor {value}, umbral {limit} (dato {origin_text}). Revisa la métrica si el problema reaparece."
        identity = json.dumps([scope, rule_id, origin, event_state, event_time], ensure_ascii=False, separators=(",", ":"))
        events.append({"id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
                       "ruleId": rule_id, "state": event_state, "value": value,
                       "threshold": limit, "at": event_time, "message": message})
    return events
