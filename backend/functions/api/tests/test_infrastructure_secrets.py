"""Infrastructure wiring for OAuth client secrets."""
from __future__ import annotations

from pathlib import Path
import unittest

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode


ROOT = Path(__file__).resolve().parents[4]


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


class OAuthSecretInfrastructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.template = yaml.load((ROOT / "infra" / "template.yaml").read_text(encoding="utf-8"),
                                 Loader=CloudFormationLoader)
        cls.resources = cls.template["Resources"]

    def test_supabase_secret_is_not_in_lambda_environment(self) -> None:
        self.assertNotIn("SupabaseClientSecret", self.template["Parameters"])
        self.assertEqual(self.template["Parameters"]["SupabaseClientSecretArn"]["Default"], "")
        for function_name in ("ApiFunction", "AlertEvaluationFunction"):
            variables = self.resources[function_name]["Properties"]["Environment"]["Variables"]
            self.assertNotIn("SUPABASE_CLIENT_SECRET", variables)
            self.assertEqual(variables["SUPABASE_CLIENT_SECRET_ARN"], {"!Ref": "SupabaseClientSecretArn"})

    def test_secret_read_permission_is_conditional_and_source_function_scoped(self) -> None:
        policy = self.resources["SupabaseOAuthSecretReadPolicy"]
        statement = policy["Properties"]["PolicyDocument"]["Statement"][0]
        api_arn = {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-api"}
        evaluator_arn = {"!Sub": "arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:${AWS::StackName}-alert-evaluator"}

        self.assertEqual(policy["Condition"], "HasSupabaseClientSecretArn")
        self.assertEqual(policy["Properties"]["Roles"], [{"!Ref": "ApiFunctionRole"}])
        self.assertEqual(statement["Action"], "secretsmanager:GetSecretValue")
        self.assertEqual(statement["Resource"], {"!Ref": "SupabaseClientSecretArn"})
        self.assertEqual(statement["Condition"], {"ArnEquals": {"lambda:SourceFunctionArn": [api_arn, evaluator_arn]}})

    def test_supabase_oauth_id_and_secret_arn_must_be_set_together(self) -> None:
        self.assertEqual(self.template["Conditions"]["HasSupabaseClientSecretArn"], {
            "!Not": [{"!Equals": [{"!Ref": "SupabaseClientSecretArn"}, ""]}],
        })
        rule = self.template["Rules"]["SupabaseOAuthConfigurationIsComplete"]
        self.assertEqual(rule["RuleCondition"], {"!Or": [
            {"!Not": [{"!Equals": [{"!Ref": "SupabaseClientId"}, ""]}]},
            {"!Not": [{"!Equals": [{"!Ref": "SupabaseClientSecretArn"}, ""]}]},
        ]})
        self.assertEqual(len(rule["Assertions"]), 2)
        self.assertTrue(all(assertion["AssertDescription"] ==
                            "Set SupabaseClientId and SupabaseClientSecretArn together."
                            for assertion in rule["Assertions"]))


if __name__ == "__main__":
    unittest.main()
