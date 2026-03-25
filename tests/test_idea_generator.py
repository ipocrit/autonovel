import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autonovel.idea_generator import DEFAULT_NOVEL_TYPE, IdeaPackOptions, generate_idea_pack


class IdeaGeneratorTests(unittest.TestCase):
    def test_generate_idea_pack_falls_back_without_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {}, clear=True):
                idea_pack, source = generate_idea_pack(
                    IdeaPackOptions(
                        novel_type=DEFAULT_NOVEL_TYPE,
                        dotenv_path=Path(tmpdir) / "missing.env",
                    )
                )

        self.assertEqual(source, "fallback")
        self.assertEqual(idea_pack["novel_type"], DEFAULT_NOVEL_TYPE)
        for key in [
            "genre",
            "premise",
            "setting",
            "core_hook",
            "target_reader",
            "tone",
            "writing_style",
        ]:
            self.assertTrue(idea_pack[key])
        self.assertGreaterEqual(len(idea_pack["must_include"]), 3)
        self.assertGreaterEqual(len(idea_pack["avoid"]), 3)


if __name__ == "__main__":
    unittest.main()
