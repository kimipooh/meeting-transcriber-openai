from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import transcribe


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRANSCRIBE_SCRIPT = PROJECT_ROOT / "transcribe.py"


class OutputPathCliTests(unittest.TestCase):
    def test_raw_json_stem_accepts_merged_json(self):
        self.assertEqual(
            transcribe.raw_json_stem(Path("meeting.final.merged.json")),
            "meeting.final",
        )

    def run_via_symlink(
        self, working_dir: Path, audio_name: str, *extra_args: str
    ) -> subprocess.CompletedProcess[str]:
        fake_modules = working_dir / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "dotenv.py").write_text(
            "def load_dotenv(*args, **kwargs):\n    return True\n",
            encoding="utf-8",
        )
        (fake_modules / "requests.py").write_text(
            textwrap.dedent(
                """
                class RequestException(Exception):
                    pass


                class Response:
                    status_code = 200
                    content = b'{"text":"test transcript"}'
                    text = content.decode()

                    def json(self):
                        return {"text": "test transcript"}


                def post(*args, **kwargs):
                    return Response()
                """
            ).lstrip(),
            encoding="utf-8",
        )

        script_root = working_dir / "script"
        script_root.mkdir()
        script_copy = script_root / "transcribe.py"
        script_copy.write_bytes(TRANSCRIBE_SCRIPT.read_bytes())
        (script_root / ".env").write_text("# test-only configuration\n", encoding="utf-8")
        script_link = working_dir / "transcribe.py"
        script_link.symlink_to(script_copy)
        audio_path = working_dir / audio_name
        audio_path.write_bytes(b"fake audio")

        env = os.environ.copy()
        env.update(
            {
                "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
                "AZURE_FOUNDRY_API_KEY": "test-key",
                "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
                "PYTHONPATH": str(fake_modules),
            }
        )
        return subprocess.run(
            [sys.executable, str(script_link), audio_name, *extra_args],
            cwd=working_dir,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_symlink_defaults_to_current_working_directory_and_preserves_stem(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            result = self.run_via_symlink(working_dir, "meeting.final.m4a")

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((working_dir / "meeting.final.raw.json").is_file())
            self.assertTrue((working_dir / "meeting.final.transcript.md").is_file())

    def test_output_dir_is_created_and_used(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            result = self.run_via_symlink(
                working_dir, "input.m4a", "--output-dir", "results/nested"
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            output_dir = working_dir / "results/nested"
            self.assertTrue((output_dir / "input.raw.json").is_file())
            self.assertTrue((output_dir / "input.transcript.md").is_file())
            self.assertFalse((working_dir / "input.raw.json").exists())


if __name__ == "__main__":
    unittest.main()
