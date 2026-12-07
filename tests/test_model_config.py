import os
import unittest

from Services import sql_agent


class ModelConfigTests(unittest.TestCase):
    def test_model_selection_uses_env_over_default(self):
        os.environ["OPENROUTER_MODEL"] = "openai/gpt-4o-mini"
        self.assertEqual(sql_agent.resolve_model_name(), "openai/gpt-4o-mini")

    def test_model_selection_uses_fallback_list_when_env_missing(self):
        os.environ.pop("OPENROUTER_MODEL", None)
        self.assertIn(sql_agent.resolve_model_name(), sql_agent.DEFAULT_MODEL_OPTIONS)


if __name__ == "__main__":
    unittest.main()
