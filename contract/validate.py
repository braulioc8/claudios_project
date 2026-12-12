"""Check that every fixture matches the contract. Run after any change to contract/.

    pip install pyyaml jsonschema
    python contract/validate.py
"""
import json
import pathlib
import sys

import yaml
from jsonschema import Draft202012Validator

HERE = pathlib.Path(__file__).parent
spec = yaml.safe_load((HERE / "openapi.yaml").read_text(encoding="utf-8"))
schemas = spec["components"]["schemas"]

# fixture file -> (schema name, is a list)
FIXTURES = {
    "connections.json": ("Connection", True),
    "services.json": ("Service", True),
    "service-metrics.json": ("MetricDescriptor", True),
    "metrics-query.json": ("Series", True),
    "costs.json": ("CostItem", True),
    "logs.json": ("LogEntry", True),
    "alert-rules.json": ("AlertRule", True),
    "alerts.json": ("AlertEvent", True),
    "dashboard.json": ("Dashboard", False),
}


def schema_for(name, is_list):
    item = {"$ref": f"#/components/schemas/{name}"}
    body = {"type": "array", "items": item} if is_list else item
    return {**body, "components": {"schemas": schemas}}


failures = 0
for fixture in sorted((HERE / "fixtures").glob("*.json")):
    if fixture.name not in FIXTURES:
        print(f"UNMAPPED {fixture.name}: add it to FIXTURES")
        failures += 1
        continue
    validator = Draft202012Validator(schema_for(*FIXTURES[fixture.name]))
    errors = list(validator.iter_errors(json.loads(fixture.read_text(encoding="utf-8"))))
    for error in errors:
        print(f"FAIL {fixture.name} at {'/'.join(map(str, error.absolute_path))}: {error.message}")
    print(f"{'ok  ' if not errors else 'FAIL'} {fixture.name}")
    failures += len(errors)

sys.exit(1 if failures else 0)
