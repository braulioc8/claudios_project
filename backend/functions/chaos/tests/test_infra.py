"""Infrastructure contract for the internal incident probe."""
from __future__ import annotations

import pathlib
import unittest

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from backend.functions.chaos.simulator import LATENCY_SECONDS


ROOT = pathlib.Path(__file__).resolve().parents[4]


class CloudFormationLoader(yaml.SafeLoader):
    pass


def _intrinsic(loader: CloudFormationLoader, suffix: str, node: yaml.Node) -> dict[str, object]:
    if isinstance(node, ScalarNode):
        value: object = loader.construct_scalar(node)
    elif isinstance(node, SequenceNode):
        value = loader.construct_sequence(node)
    elif isinstance(node, MappingNode):
        value = loader.construct_mapping(node)
    else:
        raise TypeError(f"unsupported CloudFormation node: {type(node).__name__}")
    return {f"!{suffix}": value}


CloudFormationLoader.add_multi_constructor("!", _intrinsic)


class SimulatorInfrastructureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        template_path = ROOT / "infra" / "template.yaml"
        cls.template = yaml.load(template_path.read_text(encoding="utf-8"), Loader=CloudFormationLoader)
        cls.resources = cls.template["Resources"]

    def test_api_passes_the_stack_probe_arn_and_has_only_exact_invoke_permission(self) -> None:
        api = self.resources["ApiFunction"]["Properties"]
        self.assertEqual(api["Environment"]["Variables"]["PROBE_FUNCTION_ARN"],
                         {"!GetAtt": "ChaosProbeFunction.Arn"})
        statements = api["Policies"][0]["Statement"]
        invoke_statements = [statement for statement in statements
                             if "lambda:InvokeFunction" in statement.get("Action", [])]
        self.assertEqual(len(invoke_statements), 1)
        self.assertEqual(invoke_statements[0]["Resource"], {"!GetAtt": "ChaosProbeFunction.Arn"})
        self.assertEqual(invoke_statements[0]["Condition"], {
            "ArnEquals": {"lambda:SourceFunctionArn": {
                "!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-api",
            }},
        })

    def test_probe_has_stack_scoped_name_internal_handler_and_retained_log_group(self) -> None:
        probe = self.resources["ChaosProbeFunction"]["Properties"]
        self.assertEqual(probe["FunctionName"], {"!Sub": "${AWS::StackName}-chaos"})
        self.assertEqual(probe["Handler"], "backend.functions.chaos.simulator.probe_handler")
        self.assertEqual(probe["Role"], {"!GetAtt": "ChaosProbeRole.Arn"})
        self.assertGreater(probe["Timeout"], LATENCY_SECONDS)
        self.assertNotIn("Events", probe)
        self.assertEqual(probe["LoggingConfig"]["LogGroup"], {"!Ref": "ChaosProbeLogGroup"})

        probe_role = self.resources["ChaosProbeRole"]["Properties"]
        self.assertEqual(probe_role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"]["Service"],
                         "lambda.amazonaws.com")
        probe_statement = probe_role["Policies"][0]["PolicyDocument"]["Statement"][0]
        self.assertEqual(set(probe_statement["Action"]), {"logs:CreateLogStream", "logs:PutLogEvents"})
        self.assertEqual(
            probe_statement["Resource"],
            {"!Sub": "arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:/aws/lambda/${AWS::StackName}-chaos:log-stream:*"},
        )

        log_group = self.resources["ChaosProbeLogGroup"]["Properties"]
        self.assertEqual(log_group["LogGroupName"], {"!Sub": "/aws/lambda/${AWS::StackName}-chaos"})
        self.assertEqual(log_group["RetentionInDays"], 14)


if __name__ == "__main__":
    unittest.main()
