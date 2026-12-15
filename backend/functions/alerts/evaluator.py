"""Pure evaluation of metric and month-to-date cost rules.

No AWS calls, clock reads or persistence happen here. A result is produced for
all rules, including those that cannot be evaluated. The integration layer owns
state transitions and persistence.
"""

from datetime import date, datetime, timedelta, timezone
import math

from backend.shared.redaction import redact_message


METRIC_INGESTION_GRACE = timedelta(minutes=2)


def _time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def _ref(ref):
    return (ref["connectionId"], ref["service"], ref["metric"], ref["stat"],
            ref.get("region"), tuple(sorted(ref.get("dimensions", {}).items())))


def evaluate_rules(rules, series, *, at, point_timestamps, ingestion_delay=timedelta(0)):
    """Return one assessment per rule, with an explicit reason if unavailable.

    Only one already aggregated point matching the entire window is accepted.
    The caller specifies whether point timestamps mark the start or end of a
    period. An optional ingestion delay shifts the complete evaluation window
    back while event time remains the caller-supplied `at`.
    """
    now = _time(at)
    if not isinstance(ingestion_delay, timedelta) or ingestion_delay < timedelta(0):
        raise ValueError("ingestion_delay must be a non-negative duration")
    now -= ingestion_delay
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
    if (not isinstance(provenance, dict) or provenance.get("origin") not in ("real", "estimated", "demo")
            or not isinstance(provenance.get("fetchedAt"), str)):
        result.update(status="unavailable", reason="invalid_provenance")
        return
    _time(provenance["fetchedAt"])
    firing = value > limit if op == "gt" else value < limit
    result.update(status="firing" if firing else "ok", value=value,
                  pointAt=latest.isoformat().replace("+00:00", "Z"),
                  provenance=dict(provenance))


def evaluate_cost_rule(rule, costs, *, at, max_age=timedelta(hours=24)):
    """Evaluate a month-to-date budget from CostItem values without hiding stale data.

    Forecast rules stay unavailable until a provider returns a forecast explicitly.
    Empty results are unavailable rather than zero, so a failed/empty provider cannot
    resolve an existing cost alert.
    """
    rule_id = rule.get("id")
    result = {"ruleId": rule_id}
    now = _time(at)
    if not rule_id:
        result.update(status="unavailable", reason="missing_rule_id")
        return result
    if not isinstance(rule.get("enabled"), bool):
        result.update(status="unavailable", reason="invalid_enabled")
        return result
    if not rule["enabled"]:
        result.update(status="disabled")
        return result
    try:
        target = rule["target"]
        if target["kind"] != "cost":
            result.update(status="unavailable", reason="unsupported_target")
            return result
        if target["scope"] == "forecast-month":
            result.update(status="unavailable", reason="cost_forecast_unavailable")
            return result
        if target["scope"] != "month-to-date":
            result.update(status="unavailable", reason="unsupported_cost_scope")
            return result
        if costs is None:
            result.update(status="unavailable", reason="cost_data_unavailable")
            return result
        if not isinstance(costs, (list, tuple)) or not costs:
            result.update(status="unavailable", reason="missing_cost_data")
            return result

        connection_id = target.get("connectionId")
        selected = [item for item in costs
                    if connection_id is None or item.get("connectionId") == connection_id]
        if not selected:
            result.update(status="unavailable", reason="missing_cost_data")
            return result

        period_start = date(now.year, now.month, 1).isoformat()
        amount = 0.0
        origins = set()
        fetched_times = []
        for item in selected:
            if item.get("periodStart") != period_start or item.get("periodEnd", "") > now.date().isoformat():
                result.update(status="unavailable", reason="incompatible_cost_period")
                return result
            value = item["amountUsd"]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                result.update(status="unavailable", reason="invalid_cost_amount")
                return result
            provenance = item["provenance"]
            if not isinstance(provenance, dict) or not isinstance(provenance.get("fetchedAt"), str):
                result.update(status="unavailable", reason="invalid_provenance")
                return result
            origin = provenance["origin"]
            fetched_at = _time(provenance["fetchedAt"])
            if origin not in ("real", "estimated", "demo"):
                result.update(status="unavailable", reason="invalid_provenance")
                return result
            if fetched_at > now or now - fetched_at > max_age:
                result.update(status="unavailable", reason="stale_cost_data")
                return result
            origins.add(origin)
            fetched_times.append(fetched_at)
            amount += value

        threshold = rule["threshold"]
        window = threshold["windowMinutes"]
        if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
            result.update(status="unavailable", reason="invalid_threshold")
            return result
        limit = threshold["value"]
        if not isinstance(limit, (int, float)) or isinstance(limit, bool) or not math.isfinite(limit):
            result.update(status="unavailable", reason="invalid_threshold")
            return result
        op = threshold["op"]
        if op not in ("gt", "lt"):
            result.update(status="unavailable", reason="unsupported_operator")
            return result

        # When a workspace combines providers, report the least certain source.
        origin = "demo" if "demo" in origins else "estimated" if "estimated" in origins else "real"
        fetched_at = min(fetched_times).isoformat().replace("+00:00", "Z")
        firing = amount > limit if op == "gt" else amount < limit
        result.update(status="firing" if firing else "ok", value=round(amount, 6),
                      pointAt=now.isoformat().replace("+00:00", "Z"),
                      provenance={"origin": origin, "fetchedAt": fetched_at})
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        result.clear()
        result.update(ruleId=rule_id, status="unavailable", reason="invalid_input")
    return result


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
        raw_label = rule.get("name", "")
        label = redact_message(" ".join("".join(c if c.isprintable() else " " for c in raw_label).split())) \
            if isinstance(raw_label, str) else "Regla"
        is_cost = rule.get("target", {}).get("kind") == "cost"
        unit = " USD" if is_cost else ""
        review = "Revisa el costo y la facturación." if is_cost else "Revisa la métrica y sus registros."
        recovery = "Vuelve a revisar el costo en la próxima consulta." if is_cost else "Revisa la métrica si el problema reaparece."
        if event_state == "firing":
            message = f"La regla {label} cumplió su condición: valor {value}{unit}, umbral {limit}{unit} (dato {origin_text}). {review}"
        else:
            message = f"La regla {label} volvió a la normalidad: valor {value}{unit}, umbral {limit}{unit} (dato {origin_text}). {recovery}"
        identity = json.dumps([scope, rule_id, origin, event_state, event_time], ensure_ascii=False, separators=(",", ":"))
        events.append({"id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
                       "ruleId": rule_id, "state": event_state, "value": value,
                       "threshold": limit, "at": event_time, "message": message})
    return events
