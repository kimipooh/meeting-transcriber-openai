from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import transcribe


class ManifestTests(unittest.TestCase):
    def make_manifest(self, directory: Path) -> tuple[dict, dict, str]:
        audio_path = directory / "meeting.chunks/meeting.c001.m4a"
        audio_path.parent.mkdir()
        audio_path.write_bytes(b"chunk audio")
        raw_path = directory / "meeting.chunks/meeting.c001.raw.json"
        raw_path.write_text('{"text":"dummy"}', encoding="utf-8")
        source_sha = "source-sha"
        chunk = {
            "status": "done",
            "audio_path": "meeting.chunks/meeting.c001.m4a",
            "audio_sha256": transcribe.sha256_file(audio_path),
            "raw_json_path": "meeting.chunks/meeting.c001.raw.json",
        }
        return {"source": {"sha256": source_sha}}, chunk, source_sha

    def test_atomic_save_and_load_without_bom(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            path = Path(temporary_dir) / "meeting.manifest.json"
            manifest = {"schema_version": 1, "updated_at": "old"}
            with mock.patch("transcribe.os.replace", wraps=transcribe.os.replace) as replace:
                transcribe.save_manifest(path, manifest)
            replace.assert_called_once_with(
                path.with_name(path.name + ".tmp"), path
            )
            self.assertFalse(path.with_name(path.name + ".tmp").exists())
            self.assertFalse(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertEqual(transcribe.load_manifest(path)["schema_version"], 1)

    def test_corrupt_manifest_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            path = Path(temporary_dir) / "meeting.manifest.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(transcribe.TranscriptionError):
                transcribe.load_manifest(path)
            self.assertTrue(path.exists())

    def test_reusable_chunk_requires_every_condition(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            manifest, chunk, source_sha = self.make_manifest(directory)
            self.assertTrue(
                transcribe.is_chunk_reusable(
                    directory, source_sha, manifest, chunk
                )
            )

            cases = ("pending", "in_progress", "failed")
            for status in cases:
                with self.subTest(status=status):
                    chunk["status"] = status
                    self.assertFalse(
                        transcribe.is_chunk_reusable(
                            directory, source_sha, manifest, chunk
                        )
                    )
                    self.assertEqual(chunk["status"], "pending")

    def test_missing_or_invalid_raw_audio_hash_and_source_change_are_not_reused(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            manifest, chunk, source_sha = self.make_manifest(directory)
            raw_path = directory / chunk["raw_json_path"]
            audio_path = directory / chunk["audio_path"]

            raw_path.unlink()
            self.assertFalse(
                transcribe.is_chunk_reusable(directory, source_sha, manifest, chunk)
            )
            raw_path.write_text("{", encoding="utf-8")
            chunk["status"] = "done"
            self.assertFalse(
                transcribe.is_chunk_reusable(directory, source_sha, manifest, chunk)
            )
            raw_path.write_text(json.dumps({"text": "dummy"}), encoding="utf-8")
            audio_path.write_bytes(b"changed")
            chunk["status"] = "done"
            self.assertFalse(
                transcribe.is_chunk_reusable(directory, source_sha, manifest, chunk)
            )
            chunk["audio_sha256"] = transcribe.sha256_file(audio_path)
            chunk["status"] = "done"
            self.assertFalse(
                transcribe.is_chunk_reusable(
                    directory, "changed-source", manifest, chunk
                )
            )

    def test_lock_acquire_double_acquire_and_release(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            lock_path = Path(temporary_dir) / "meeting.manifest.lock"
            transcribe.acquire_lock(lock_path)
            self.assertIn("pid=", lock_path.read_text(encoding="utf-8"))
            with self.assertRaises(transcribe.TranscriptionError):
                transcribe.acquire_lock(lock_path)
            transcribe.release_lock(lock_path)
            self.assertFalse(lock_path.exists())


if __name__ == "__main__":
    unittest.main()
