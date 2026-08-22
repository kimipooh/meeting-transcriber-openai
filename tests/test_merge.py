from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import transcribe


class MergeTests(unittest.TestCase):
    def write_chunk(self, directory: Path, name: str, payload: dict) -> str:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return name

    def manifest(self, directory: Path, second_has_segments: bool = True) -> dict:
        first = {
            "text": "dummy first",
            "task": "transcribe",
            "duration": 10.0,
            "segments": [
                {
                    "type": "transcript.text.segment",
                    "text": "first later",
                    "speaker": "A",
                    "start": 2.0,
                    "end": 3.0,
                    "id": "seg_1",
                },
                {
                    "type": "transcript.text.segment",
                    "text": "first same",
                    "speaker": "B",
                    "start": 2.0,
                    "end": 2.5,
                    "id": "seg_2",
                },
            ],
            "usage": {"total_tokens": 10, "input_tokens": 4},
        }
        second = {
            "text": "dummy second",
            "task": "transcribe",
            "duration": 8.0,
            "usage": {"total_tokens": 12, "other": "kept"},
        }
        if second_has_segments:
            second["segments"] = [
                {
                    "type": "transcript.text.segment",
                    "text": "second",
                    "speaker": "A",
                    "start": 1.0,
                    "end": 2.0,
                    "id": "seg_0",
                }
            ]
        first_path = self.write_chunk(directory, "meeting.chunks/c1.raw.json", first)
        second_path = self.write_chunk(directory, "meeting.chunks/c2.raw.json", second)
        return {
            "source": {
                "name": "meeting.m4a",
                "duration_seconds": 18.0,
                "sha256": "dummy-source-sha",
            },
            "chunks": [
                {
                    "index": 1,
                    "id": "c001",
                    "offset_seconds": 0.0,
                    "duration_seconds": 10.0,
                    "status": "done",
                    "raw_json_path": first_path,
                },
                {
                    "index": 2,
                    "id": "c002",
                    "offset_seconds": 10.0,
                    "duration_seconds": 8.0,
                    "status": "done",
                    "raw_json_path": second_path,
                },
            ],
        }

    def test_merge_absolute_time_namespace_stable_sort_text_and_usage(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged = transcribe.merge_chunk_results(
                self.manifest(directory), directory
            )
            self.assertEqual(merged["text"], "dummy first\ndummy second")
            self.assertEqual(
                [item["id"] for item in merged["segments"]],
                ["c001-seg_1", "c001-seg_2", "c002-seg_0"],
            )
            second = merged["segments"][2]
            self.assertEqual(second["start"], 11.0)
            self.assertEqual(second["end"], 12.0)
            self.assertEqual(second["speaker"], "c002-A")
            self.assertEqual(second["chunk_speaker"], "A")
            self.assertEqual(second["chunk_start"], 1.0)
            self.assertEqual(merged["usage"]["total_tokens"], 22)
            self.assertEqual(
                merged["usage"]["per_chunk"][1]["usage"]["other"], "kept"
            )

    def test_chunk_without_segments_and_boundary_comment(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged = transcribe.merge_chunk_results(
                self.manifest(directory, second_has_segments=False), directory
            )
            self.assertEqual(
                merged["merge"]["chunks_without_segments"], ["c002"]
            )
            markdown = transcribe.markdown_with_chunk_boundaries(
                merged, "meeting.m4a"
            )
            comment = "<!-- chunk boundary: c001 -> c002 @ 00:00:10 -->"
            self.assertIn(comment, markdown)
            self.assertGreater(markdown.index(comment), markdown.index("first same"))
            self.assertIn(
                "話者分離segmentを取得できないchunkがあります: c002",
                markdown,
            )

    def test_merged_speaker_map_has_chunk_ranges_and_namespaced_ids(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged = transcribe.merge_chunk_results(
                self.manifest(directory), directory
            )
            merged_path = directory / "meeting.merged.json"
            merged_path.write_text(json.dumps(merged), encoding="utf-8")
            output = transcribe.export_speakers(merged_path, merged)
            self.assertFalse(output.read_bytes().startswith(b"\xef\xbb\xbf"))
            text = output.read_text(encoding="utf-8")
            self.assertIn("# c001 = 00:00:00 - 00:00:10", text)
            self.assertIn("c001-A=", text)
            self.assertIn("# c002 = 00:00:10 - 00:00:18", text)
            self.assertIn("c002-A=", text)
            speaker_map = transcribe.load_speaker_map(output)
            self.assertIn("c001-A", speaker_map)
            self.assertIn("c002-A", speaker_map)

    def test_merged_json_has_no_bom_and_markdown_has_bom(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            manifest = self.manifest(directory)
            merged = transcribe.merge_chunk_results(manifest, directory)
            merged_path, markdown_path = transcribe.write_merged_outputs(
                Path("meeting.m4a"), directory, manifest, merged
            )
            self.assertFalse(merged_path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertTrue(markdown_path.read_bytes().startswith(b"\xef\xbb\xbf"))


if __name__ == "__main__":
    unittest.main()
