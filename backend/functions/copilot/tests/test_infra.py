"""The model the assistant calls, its permission and its price must name the same model."""
import pathlib
import re
import unittest

from backend.functions.copilot.assistant import USD_PER_MILLION

TEMPLATE = pathlib.Path(__file__).resolve().parents[4] / "infra" / "template.yaml"


class ModelTest(unittest.TestCase):
    def test_the_model_is_allowed_in_every_region_of_its_profile_and_has_a_price(self):
        template = TEMPLATE.read_text(encoding="utf-8")
        model = re.search(r"COPILOT_MODEL: (\S+)", template).group(1)
        self.assertIn(model, USD_PER_MILLION)
        self.assertIn(f":inference-profile/{model}\n", template)
        base = model.removeprefix("us.")
        for region in ("us-east-1", "us-east-2", "us-west-2"):   # where the US profile can send a request from Ohio
            self.assertIn(f"arn:aws:bedrock:{region}::foundation-model/{base}\n", template)


if __name__ == "__main__":
    unittest.main()
