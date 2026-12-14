import importlib.util
import json
import unittest
from pathlib import Path

from backend.connectors.aws.auth import _READ_ACTIONS, _SESSION_POLICY

HAS_YAML = importlib.util.find_spec("yaml") is not None
if HAS_YAML:
    import yaml

ROOT = Path(__file__).resolve().parents[4]


@unittest.skipUnless(HAS_YAML, "install PyYAML to inspect the CloudFormation template")
class TemplateTests(unittest.TestCase):
    def test_trust_and_session_permissions_match(self):
        class Loader(yaml.SafeLoader):
            pass
        Loader.add_constructor("!Ref", lambda loader, node: {"Ref": loader.construct_scalar(node)})
        Loader.add_constructor("!GetAtt", lambda loader, node: {"Fn::GetAtt": loader.construct_scalar(node)})
        template = yaml.load((ROOT / "infra" / "connect-role.yaml").read_text(encoding="utf-8"), Loader=Loader)
        role = template["Resources"]["ReadOnlyRole"]["Properties"]
        trust = role["AssumeRolePolicyDocument"]["Statement"][0]
        self.assertEqual(trust["Principal"]["AWS"], {"Ref": "ClaudiosPrincipalArn"})
        self.assertEqual(trust["Condition"]["StringEquals"]["sts:ExternalId"], {"Ref": "ExternalId"})
        actions = role["Policies"][0]["PolicyDocument"]["Statement"][0]["Action"]
        policy = json.loads(_SESSION_POLICY)
        self.assertEqual(set(actions), set(_READ_ACTIONS))
        self.assertEqual(set(policy["Statement"][1]["NotAction"]), set(actions))
        self.assertEqual(policy["Statement"][1]["Effect"], "Deny")
        for unused_action in (
            "cloudwatch:DescribeAlarmsForMetric", "logs:StartQuery", "logs:GetQueryResults",
            "ce:GetCostForecast", "iam:ListAccountAliases",
        ):
            self.assertNotIn(unused_action, actions)
        self.assertLessEqual(len(_SESSION_POLICY), 2048)


if __name__ == "__main__":
    unittest.main()
