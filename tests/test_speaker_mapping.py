from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRANSCRIBE_SCRIPT = PROJECT_ROOT / "transcribe.py"


class SpeakerMappingCliTests(unittest.TestCase):
    def run_cli(
        self, working_dir: Path, *args: str
    ) -> subprocess.CompletedProcess[str]:
        fake_modules = working_dir / "fake_modules"
        fake_modules.mkdir(exist_ok=True)
        (fake_modules / "dotenv.py").write_text(
            "def load_dotenv(*args, **kwargs):\n    return True\n", encoding="utf-8"
        )
        (fake_modules / "requests.py").write_text(
            "class RequestException(Exception):\n    pass\n", encoding="utf-8"
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(fake_modules)
        return subprocess.run(
            [sys.executable, str(TRANSCRIBE_SCRIPT), *args],
            cwd=working_dir,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )

    def write_raw_json(self, directory: Path) -> Path:
        raw_path = directory / "input-2min.raw.json"
        payload = {
            "segments": [
                {"speaker": "A", "start": 5.556, "text": "すいません……"},
                {"speaker": "B", "start": 12, "text": "こんにちは"},
                {"speaker": "A", "start": 18, "text": "続きです"},
                {"speaker": "C", "start": 21, "text": "未マッピング"},
            ]
        }
        raw_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return raw_path

    def test_export_and_named_markdown_preserve_source_files(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            raw_path = self.write_raw_json(working_dir)
            original_raw = raw_path.read_bytes()
            original_markdown = working_dir / "input-2min.transcript.md"
            original_markdown.write_text("original\n", encoding="utf-8")
            original_markdown_bytes = original_markdown.read_bytes()

            export_result = self.run_cli(
                working_dir, raw_path.name, "--export-speakers"
            )
            self.assertEqual(export_result.returncode, 0, export_result.stderr)
            speakers_path = working_dir / "input-2min.speakers.txt"
            self.assertEqual(
                speakers_path.read_text(encoding="utf-8"),
                "# Speaker mapping\nA=\nB=\nC=\n",
            )

            speakers_path.write_text(
                "# コメント\n\n A = Alice Smith \nB=Bob\nC=\n",
                encoding="utf-8",
            )
            named_result = self.run_cli(
                working_dir, raw_path.name, "--speaker-map", speakers_path.name
            )
            self.assertEqual(named_result.returncode, 0, named_result.stderr)
            named_path = working_dir / "input-2min.transcript.named.md"
            named_text = named_path.read_text(encoding="utf-8-sig")
            self.assertIn("## 00:00:05 Alice Smith", named_text)
            self.assertIn("## 00:00:12 Bob", named_text)
            self.assertIn("## 00:00:21 C", named_text)
            self.assertTrue(named_path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertEqual(raw_path.read_bytes(), original_raw)
            self.assertEqual(original_markdown.read_bytes(), original_markdown_bytes)

    def test_output_dir_is_used_for_derived_outputs(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            raw_path = self.write_raw_json(working_dir)
            map_path = working_dir / "map.txt"
            map_path.write_text("A=Alice\n", encoding="utf-8")

            export_result = self.run_cli(
                working_dir,
                raw_path.name,
                "--export-speakers",
                "--output-dir",
                "results",
            )
            named_result = self.run_cli(
                working_dir,
                raw_path.name,
                "--speaker-map",
                map_path.name,
                "--output-dir",
                "results",
            )

            self.assertEqual(export_result.returncode, 0, export_result.stderr)
            self.assertEqual(named_result.returncode, 0, named_result.stderr)
            self.assertTrue(
                (working_dir / "results/input-2min.speakers.txt").is_file()
            )
            self.assertTrue(
                (working_dir / "results/input-2min.transcript.named.md").is_file()
            )

    def test_invalid_and_duplicate_mapping_lines_are_errors(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            raw_path = self.write_raw_json(working_dir)

            for contents, expected in (
                ("invalid line\n", "不正"),
                ("A=Alice\nA=Bob\n", "重複"),
            ):
                with self.subTest(contents=contents):
                    map_path = working_dir / "map.txt"
                    map_path.write_text(contents, encoding="utf-8")
                    result = self.run_cli(
                        working_dir,
                        raw_path.name,
                        "--speaker-map",
                        map_path.name,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(expected, result.stderr)

    def test_missing_files_invalid_json_and_missing_speakers_are_errors(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            working_dir = Path(temporary_dir)
            missing_raw = self.run_cli(
                working_dir, "missing.raw.json", "--export-speakers"
            )
            self.assertEqual(missing_raw.returncode, 1)
            self.assertIn("raw JSON", missing_raw.stderr)

            invalid_raw = working_dir / "invalid.raw.json"
            invalid_raw.write_text("{", encoding="utf-8")
            invalid_result = self.run_cli(
                working_dir, invalid_raw.name, "--export-speakers"
            )
            self.assertEqual(invalid_result.returncode, 1)
            self.assertIn("解析に失敗", invalid_result.stderr)

            no_speakers = working_dir / "no-speakers.raw.json"
            no_speakers.write_text(
                '{"segments": [{"text": "test"}]}', encoding="utf-8"
            )
            no_speakers_result = self.run_cli(
                working_dir, no_speakers.name, "--export-speakers"
            )
            self.assertEqual(no_speakers_result.returncode, 1)
            self.assertIn("speaker segment", no_speakers_result.stderr)

            raw_path = self.write_raw_json(working_dir)
            missing_map = self.run_cli(
                working_dir,
                raw_path.name,
                "--speaker-map",
                "missing-speakers.txt",
            )
            self.assertEqual(missing_map.returncode, 1)
            self.assertIn("speaker map", missing_map.stderr)


if __name__ == "__main__":
    unittest.main()
