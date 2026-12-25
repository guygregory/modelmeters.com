"""Exercise the summary CLI without contacting the model or writing to the archive."""

import os
import runpy
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class SummaryPromptTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.script = shutil.copy(ROOT / "ai-summary.py", root)
        self.prompt = root / "prompts" / "ai-summary.md"
        self.prompt.parent.mkdir()
        shutil.copy(ROOT / "prompts" / self.prompt.name, self.prompt)
        self.data = root / "monthly" / "partial" / "2025-05-01.ndjson"
        self.data.parent.mkdir(parents=True)
        self.data.write_text(
            '{"productName":"Example","meterName":"{mini} Inp Tokens","unitPrice":5e-05,"unitOfMeasure":"1K"}\n',
            encoding="utf-8",
        )
        self.output = root / "monthly" / "aisummary" / "2025-05-01.md"
        env = {
            "AZURE_OPENAI_API_KEY": "test",
            "AZURE_OPENAI_V1_API_ENDPOINT": "https://example.invalid/",
            "AZURE_OPENAI_API_MODEL": "test-model",
        }
        self.enterContext(patch.dict(os.environ, env))
        self.client = self.enterContext(patch("openai.OpenAI"))

    def run_script(self, *args):
        with patch.object(sys, "argv", [str(self.script), "--date", self.data.stem, *args]):
            runpy.run_path(str(self.script), run_name="__main__")

    def test_prompt_and_meter_data_are_separate(self):
        create = self.client.return_value.responses.create
        create.return_value.status = "completed"
        create.return_value.output_text = "### Example\n\n- **Mini** — $0.00005/1k tokens."
        create.return_value.usage = None

        self.run_script()

        create.assert_called_once()
        request = create.call_args.kwargs
        self.assertEqual(request["instructions"], self.prompt.read_text(encoding="utf-8").strip())
        self.assertEqual(request["input"], self.data.read_text(encoding="utf-8"))
        self.assertEqual(request["tools"][0]["server_label"], "MicrosoftLearn")
        markdown = self.output.read_text(encoding="utf-8")
        self.assertTrue(markdown.startswith(f"# 1 May 2025\n\n{create.return_value.output_text}\n\n"))
        self.assertIn("This summary was AI-generated", markdown)

    def test_missing_prompt_is_only_an_error_when_generating(self):
        self.prompt.unlink()
        with self.assertRaises(SystemExit) as error:
            self.run_script()
        self.assertEqual(error.exception.code, 4)
        self.assertFalse(self.output.exists())

        self.output.parent.mkdir()
        self.output.write_text("Reviewed summary", encoding="utf-8")
        with self.assertRaises(SystemExit) as skipped:
            self.run_script()
        self.assertEqual(skipped.exception.code, 0)
        self.client.assert_not_called()

    def test_blank_or_unreadable_inputs_stop_before_api_call(self):
        for path in (self.prompt, self.data):
            original = path.read_bytes()
            for content in (b" \n", b"\xff"):
                with self.subTest(path=path, content=content):
                    path.write_bytes(content)
                    with self.assertRaises(SystemExit) as error:
                        self.run_script()
                    self.assertEqual(error.exception.code, 4)
                    self.client.assert_not_called()
                    self.assertFalse(self.output.exists())
            path.write_bytes(original)

    def test_force_preserves_previous_summary_on_incomplete_or_empty_response(self):
        self.output.parent.mkdir()
        self.output.write_text("Reviewed summary", encoding="utf-8")
        response = self.client.return_value.responses.create.return_value
        for status, text in (("incomplete", "### Partial"), ("completed", "  ")):
            with self.subTest(status=status):
                response.status = status
                response.output_text = text
                with self.assertRaises(SystemExit) as error:
                    self.run_script("--force")
                self.assertEqual(error.exception.code, 5)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "Reviewed summary")
