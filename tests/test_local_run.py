import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.local_run import load_local_settings


class LocalSettingsTests(unittest.TestCase):
    def test_local_file_overrides_stale_terminal_settings(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "GEMINI_API_KEY": "old-placeholder", "OPENAI_API_KEY": "old-placeholder",
            "DOCTORAI_MODEL_MODE": "demo"
        }):
            file = Path(tmp) / ".env"
            file.write_text("GEMINI_API_KEY=synthetic-test-key\nOPENAI_API_KEY=\nDOCTORAI_MODEL_MODE=gemini\n")
            load_local_settings(file)
            self.assertEqual(os.environ["GEMINI_API_KEY"], "synthetic-test-key")
            self.assertEqual(os.environ["OPENAI_API_KEY"], "")
            self.assertEqual(os.environ["DOCTORAI_MODEL_MODE"], "gemini")

    def test_missing_local_file_fails_with_instruction(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SystemExit, "Copy .env.example"):
                load_local_settings(Path(tmp) / ".env")
