import unittest
from pathlib import Path

from autonovel.config import load_runtime_env, parse_dotenv


class ConfigTests(unittest.TestCase):
    def test_parse_dotenv_ignores_comments_and_unquotes_values(self) -> None:
        parsed = parse_dotenv(
            """
            # comment
            OPENAI_API_KEY="sk-test"
            AUTONOVEL_MODEL=gpt-5-mini
            EMPTY=
            """
        )
        self.assertEqual(parsed["OPENAI_API_KEY"], "sk-test")
        self.assertEqual(parsed["AUTONOVEL_MODEL"], "gpt-5-mini")
        self.assertEqual(parsed["EMPTY"], "")

    def test_load_runtime_env_reads_dotenv_file(self) -> None:
        temp_path = Path(__file__).resolve().parent / ".tmp.env"
        temp_path.write_text("AUTONOVEL_MODEL=gpt-5.4\n", encoding="utf-8")
        try:
            env = load_runtime_env(temp_path)
            self.assertEqual(env["AUTONOVEL_MODEL"], "gpt-5.4")
        finally:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

