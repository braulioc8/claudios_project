"""Unit tests for the curated AWS catalog against contract/openapi.yaml."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from backend.catalog import (
    build_metric_descriptor,
    get_curated_descriptors,
    get_service_display_name,
    is_curated_service,
    load_catalog,
    resolve_billing_service_key,
    sort_descriptors,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def _metric_descriptor_validator() -> Draft202012Validator:
    spec = yaml.safe_load((REPO_ROOT / "contract" / "openapi.yaml").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    schema = {
        "$ref": "#/components/schemas/MetricDescriptor",
        "components": {"schemas": schemas},
    }
    return Draft202012Validator(schema)


def test_all_curated_services_validate_against_contract() -> None:
    catalog = load_catalog()
    validator = _metric_descriptor_validator()

    assert len(catalog["services"]) == 10
    for service_key in catalog["services"]:
        assert is_curated_service(service_key) is True
        descriptors = get_curated_descriptors(
            "conn-aws-1",
            service_key,
            dimensions={"Resource": "demo"},
            region="us-east-2",
        )
        assert 3 <= len(descriptors) <= 6
        for descriptor in descriptors:
            errors = list(validator.iter_errors(descriptor))
            assert errors == [], f"{service_key} descriptor invalid: {errors}"
            assert descriptor["curated"] is True
            assert descriptor["ref"]["region"] == "us-east-2"


def test_lambda_matches_contract_fixture_fields() -> None:
    fixture = json.loads(
        (REPO_ROOT / "contract" / "fixtures" / "service-metrics.json").read_text(encoding="utf-8")
    )
    descriptors = get_curated_descriptors(
        "conn-aws-1",
        "AWS/Lambda",
        dimensions={"FunctionName": "claudios-chaos"},
        region="us-east-2",
    )

    assert [d["ref"]["metric"] for d in descriptors] == [f["ref"]["metric"] for f in fixture]
    for generated, expected in zip(descriptors, fixture, strict=True):
        assert generated["ref"] == expected["ref"]
        assert generated["label"] == expected["label"]
        assert generated["unit"] == expected["unit"]
        assert generated["curated"] is True
        if "suggestedAlert" in expected:
            assert generated["suggestedAlert"] == expected["suggestedAlert"]


def test_generic_fallback_for_uncurated_service_and_metric() -> None:
    validator = _metric_descriptor_validator()

    unknown_service_desc = build_metric_descriptor(
        "conn-aws-1",
        "AWS/Events",
        "Invocations",
        region="us-east-2",
        unit="Count",
    )
    extra_metric_desc = build_metric_descriptor(
        "conn-aws-1",
        "AWS/Lambda",
        "ConcurrentExecutions",
        stat="Maximum",
        unit="Count",
    )

    for desc in (unknown_service_desc, extra_metric_desc):
        assert list(validator.iter_errors(desc)) == []
        assert desc["curated"] is False

    assert unknown_service_desc["label"] == "Invocations"
    assert unknown_service_desc["ref"]["stat"] == "Average"
    assert extra_metric_desc["ref"]["stat"] == "Maximum"
    assert "dimensions" not in extra_metric_desc["ref"]


def test_sort_descriptors_places_curated_first_in_catalog_order() -> None:
    items = [
        build_metric_descriptor("conn-aws-1", "AWS/Lambda", "ZebraMetric"),
        build_metric_descriptor("conn-aws-1", "AWS/Lambda", "Duration"),
        build_metric_descriptor("conn-aws-1", "AWS/Lambda", "AlphaMetric"),
        build_metric_descriptor("conn-aws-1", "AWS/Lambda", "Errors"),
    ]
    ordered = sort_descriptors(items, service_key="AWS/Lambda")
    assert [d["ref"]["metric"] for d in ordered] == [
        "Errors",
        "Duration",
        "AlphaMetric",
        "ZebraMetric",
    ]


def test_service_display_name_and_billing_aliases() -> None:
    assert get_service_display_name("AWS/Lambda") == "Lambda"
    assert get_service_display_name("AWS/Events") == "Events"
    assert is_curated_service("AWS/Events") is False
    assert resolve_billing_service_key("AWS Lambda") == "AWS/Lambda"
    assert resolve_billing_service_key("Amazon Simple Storage Service") == "AWS/S3"
    assert resolve_billing_service_key("AWS Support") == "AWS Support"


def test_invalid_stat_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unsupported stat"):
        build_metric_descriptor("conn-aws-1", "AWS/Lambda", "Errors", stat="Median")


def test_s3_apigateway_and_cloudfront_defaults() -> None:
    s3_metrics = {
        d["ref"]["metric"]: d
        for d in get_curated_descriptors("conn-aws-1", "AWS/S3", region="us-east-2")
    }
    assert "BucketSizeBytes" in s3_metrics
    assert "NumberOfObjects" in s3_metrics
    assert "suggestedAlert" not in s3_metrics["5xxErrors"]
    assert "suggestedAlert" not in s3_metrics["AllRequests"]
    assert "request metrics" in s3_metrics["5xxErrors"]["description"].lower()

    apigw_metrics = {
        d["ref"]["metric"]
        for d in get_curated_descriptors("conn-aws-1", "AWS/ApiGateway", region="us-east-2")
    }
    assert {"5XXError", "4XXError", "5xx", "4xx"}.issubset(apigw_metrics)

    cf_metrics = {
        d["ref"]["metric"]
        for d in get_curated_descriptors("conn-aws-1", "AWS/CloudFront", region="us-east-1")
    }
    assert "TotalErrorRate" in cf_metrics
    assert "CacheHitRate" not in cf_metrics


def test_stat_override_drops_suggested_alert_and_dimensions_tiebreak_order() -> None:
    default_duration = build_metric_descriptor("conn-aws-1", "AWS/Lambda", "Duration")
    avg_duration = build_metric_descriptor(
        "conn-aws-1", "AWS/Lambda", "Duration", stat="Average"
    )
    assert "suggestedAlert" in default_duration
    assert avg_duration["curated"] is True
    assert avg_duration["ref"]["stat"] == "Average"
    assert "suggestedAlert" not in avg_duration

    fn_b = build_metric_descriptor(
        "conn-aws-1", "AWS/Lambda", "Errors", dimensions={"FunctionName": "fn-b"}
    )
    fn_a = build_metric_descriptor(
        "conn-aws-1", "AWS/Lambda", "Errors", dimensions={"FunctionName": "fn-a"}
    )
    ordered = sort_descriptors([fn_b, fn_a], service_key="AWS/Lambda")
    assert [d["ref"]["dimensions"]["FunctionName"] for d in ordered] == ["fn-a", "fn-b"]
