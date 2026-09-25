from __future__ import annotations

import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from contextlib import redirect_stdout

import transcribe


class LongAudioWorkflowTests(unittest.TestCase):
    def test_cli_dependent_options_require_auto_split(self):
        for arguments in (
            ["input.m4a", "--target-size-mb", "10"],
            ["input.m4a", "--split-only"],
        ):
            with self.subTest(arguments=arguments), self.assertRaises(SystemExit):
                transcribe.parse_args(arguments)

    def test_oversize_without_auto_split_has_guidance(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "oversize.m4a"
            with source.open("wb") as output:
                output.truncate(transcribe.MAX_FILE_SIZE + 1)
            with mock.patch("transcribe.load_config") as load_config:
                result = transcribe.main([str(source)])
            self.assertEqual(result, 1)
            load_config.assert_not_called()

    def test_split_only_small_input_has_zero_http_posts(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "short.m4a"
            source.write_bytes(b"short")
            output = io.StringIO()
            with redirect_stdout(output), mock.patch("transcribe.probe_duration", return_value=1200.0), mock.patch(
                "transcribe.post_transcription"
            ) as post, mock.patch("transcribe.run_long_audio") as long_audio:
                result = transcribe.main(
                    [str(source), "--auto-split", "--split-only"]
                )
            self.assertEqual(result, 0)
            self.assertIn("入力ファイルは25MB以下かつ1200秒以下のため分割は不要です。", output.getvalue())
            post.assert_not_called()
            long_audio.assert_not_called()

    def test_plain_model_small_auto_split_keeps_existing_no_split_message(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "plain.m4a"
            source.write_bytes(b"audio")
            output = io.StringIO()
            with redirect_stdout(output), mock.patch("transcribe.probe_duration") as probe:
                result = transcribe.main([
                    str(source), "--model", "gpt-transcribe", "--auto-split", "--split-only"
                ])
            self.assertEqual(result, 0)
            self.assertIn("入力ファイルは25MB以下のため分割は不要です。", output.getvalue())
            probe.assert_not_called()

    def test_small_but_long_auto_split_uses_long_path(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "long.m4a"
            source.write_bytes(b"audio")
            with mock.patch("transcribe.probe_duration", return_value=1800.0), mock.patch(
                "transcribe.run_long_audio", return_value=None
            ) as long_audio, mock.patch("transcribe.post_transcription") as post:
                result = transcribe.main([str(source), "--auto-split", "--split-only"])
            self.assertEqual(result, 0)
            long_audio.assert_called_once()
            post.assert_not_called()

    def test_plain_model_small_auto_split_does_not_probe_duration(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "plain.m4a"
            source.write_bytes(b"audio")
            with mock.patch("transcribe.probe_duration") as probe, mock.patch(
                "transcribe.run_long_audio"
            ) as long_audio:
                result = transcribe.main([str(source), "--model", "gpt-transcribe",
                                          "--auto-split", "--split-only"])
            self.assertEqual(result, 0)
            probe.assert_not_called()
            long_audio.assert_not_called()

    def test_resume_rejects_overlong_pending_chunk_without_changes(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest_path, manifest, _ = self.make_process_manifest(directory)
            manifest["source"]["sha256"] = transcribe.sha256_file(source)
            manifest["chunks"][2]["duration_seconds"] = 1800.0
            transcribe.save_manifest(manifest_path, manifest)
            before = {path: path.read_bytes() for path in directory.rglob("*") if path.is_file()}
            for split_only in (True, False):
                with self.subTest(split_only=split_only), mock.patch(
                    "transcribe.require_ffmpeg"
                ), mock.patch("transcribe.post_transcription") as post, mock.patch(
                    "transcribe.build_chunks"
                ) as build:
                    with self.assertRaisesRegex(transcribe.TranscriptionError,
                                                r"c003.*1800.*1500.*--output-dir"):
                        transcribe.run_long_audio(
                            source, directory, transcribe.TARGET_SIZE_BYTES,
                            split_only, None if split_only else {},
                        )
                post.assert_not_called()
                build.assert_not_called()
                self.assertEqual(before, {path: path.read_bytes() for path in directory.rglob("*") if path.is_file()})

    def test_resume_allows_pending_chunk_within_api_limit(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest_path, manifest, _ = self.make_process_manifest(directory)
            manifest["source"]["sha256"] = transcribe.sha256_file(source)
            manifest["chunks"][2]["duration_seconds"] = 1400.0
            transcribe.save_manifest(manifest_path, manifest)
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ) as process, mock.patch("transcribe.merge_chunk_results", return_value={"text": "ok"}), mock.patch(
                "transcribe.write_merged_outputs", return_value=(directory / "meeting.merged.json", directory / "meeting.transcript.md")
            ):
                transcribe.run_long_audio(source, directory, transcribe.TARGET_SIZE_BYTES,
                                          False, {})
            process.assert_called_once()

    def test_ffmpeg_requirement_is_checked_only_for_oversize_auto_split(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            source = Path(temporary_dir) / "oversize.m4a"
            with source.open("wb") as output:
                output.truncate(transcribe.MAX_FILE_SIZE + 1)
            with mock.patch("transcribe.require_ffmpeg") as require:
                without_auto = transcribe.main([str(source)])
            self.assertEqual(without_auto, 1)
            require.assert_not_called()

            with mock.patch(
                "transcribe.load_config",
                return_value={
                    "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
                    "AZURE_FOUNDRY_API_KEY": "test-key",
                    "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
                },
            ), mock.patch(
                "transcribe.require_ffmpeg",
                side_effect=transcribe.TranscriptionError("ffmpeg missing"),
            ) as require:
                with_auto = transcribe.main([str(source), "--auto-split"])
            self.assertEqual(with_auto, 1)
            require.assert_called_once()

    def make_process_manifest(self, directory: Path) -> tuple[Path, dict, str]:
        chunks_dir = directory / "meeting.chunks"
        chunks_dir.mkdir()
        source_sha = "source-sha"
        chunks = []
        for index in range(1, 4):
            chunk_id = f"c{index:03d}"
            audio_path = chunks_dir / f"meeting.{chunk_id}.m4a"
            audio_path.write_bytes(f"audio-{index}".encode())
            raw_path = chunks_dir / f"meeting.{chunk_id}.raw.json"
            status = "done" if index < 3 else "pending"
            if status == "done":
                raw_path.write_text(
                    json.dumps({"text": f"done-{index}"}), encoding="utf-8"
                )
            chunks.append(
                {
                    "index": index,
                    "id": chunk_id,
                    "audio_path": str(audio_path.relative_to(directory)),
                    "audio_sha256": transcribe.sha256_file(audio_path),
                    "raw_json_path": str(raw_path.relative_to(directory)),
                    "offset_seconds": float((index - 1) * 60),
                    "duration_seconds": 60.0,
                    "status": status,
                    "started_at": None,
                    "completed_at": None,
                    "attempts": 0,
                    "error": None,
                }
            )
        manifest = {
            "schema_version": 1,
            "created_at": transcribe.now_iso8601(),
            "updated_at": transcribe.now_iso8601(),
            "source": {"sha256": source_sha},
            "api": {"language": "ja"},
            "chunks": chunks,
        }
        manifest_path = directory / "meeting.manifest.json"
        transcribe.save_manifest(manifest_path, manifest)
        return manifest_path, manifest, source_sha

    def test_resume_sends_only_one_of_three_chunks(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            manifest_path, manifest, source_sha = self.make_process_manifest(directory)
            response = json.dumps({"text": "third"}).encode()
            config = {
                "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
                "AZURE_FOUNDRY_API_KEY": "test-key",
                "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
            }
            def post_once(*_args, **_kwargs):
                saved = transcribe.load_manifest(manifest_path)
                self.assertEqual(saved["chunks"][2]["status"], "in_progress")
                return response, {"text": "third"}

            with mock.patch("transcribe.post_transcription", side_effect=post_once) as post:
                transcribe.process_chunks(
                    manifest_path, manifest, source_sha, config
                )
            self.assertEqual(post.call_count, 1)
            self.assertTrue(all(item["status"] == "done" for item in manifest["chunks"]))
            self.assertEqual(manifest["chunks"][2]["attempts"], 1)
            self.assertEqual(
                (directory / manifest["chunks"][2]["raw_json_path"]).read_bytes(),
                response,
            )

    def test_chunk_failure_is_redacted_saved_and_fail_fast(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            manifest_path, manifest, source_sha = self.make_process_manifest(directory)
            manifest["chunks"][0]["status"] = "pending"
            config = {
                "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
                "AZURE_FOUNDRY_API_KEY": "test-key",
                "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
            }
            failure = transcribe.TranscriptionError(
                "test-key https://example.test test-deployment request failed"
            )
            with mock.patch(
                "transcribe.post_transcription", side_effect=failure
            ) as post:
                with self.assertRaises(transcribe.TranscriptionError):
                    transcribe.process_chunks(
                        manifest_path, manifest, source_sha, config
                    )
            self.assertEqual(post.call_count, 1)
            self.assertEqual(manifest["chunks"][0]["status"], "failed")
            self.assertNotIn("test-key", manifest["chunks"][0]["error"])
            self.assertNotIn("https://example.test", manifest["chunks"][0]["error"])
            self.assertNotIn("test-deployment", manifest["chunks"][0]["error"])

    def minimal_manifest(self, source: Path) -> dict:
        return {
            "schema_version": 1,
            "created_at": transcribe.now_iso8601(),
            "updated_at": transcribe.now_iso8601(),
            "source": {"sha256": transcribe.sha256_file(source)},
            "api": {"language": "ja"},
            "split": {"chunk_seconds": 60, "chunk_dir": "source.chunks"},
            "chunks": [],
        }

    def test_lock_removed_on_normal_exit_exception_and_keyboard_interrupt(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "source.wav"
            source.write_bytes(b"source")
            lock_path = directory / "source.manifest.lock"
            manifest = self.minimal_manifest(source)
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.build_chunks", return_value=manifest
            ), mock.patch("transcribe.post_transcription") as post:
                transcribe.run_long_audio(
                    source, directory, transcribe.TARGET_SIZE_BYTES, True, None
                )
            post.assert_not_called()
            self.assertFalse(lock_path.exists())

            for exception in (
                transcribe.TranscriptionError("failure"),
                KeyboardInterrupt(),
            ):
                manifest_path = directory / "source.manifest.json"
                if manifest_path.exists():
                    manifest_path.unlink()
                with self.subTest(exception=type(exception).__name__), mock.patch(
                    "transcribe.require_ffmpeg"
                ), mock.patch("transcribe.build_chunks", return_value=manifest), mock.patch(
                    "transcribe.process_chunks", side_effect=exception
                ):
                    with self.assertRaises(type(exception)):
                        transcribe.run_long_audio(
                            source,
                            directory,
                            transcribe.TARGET_SIZE_BYTES,
                            False,
                            {
                                "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
                                "AZURE_FOUNDRY_API_KEY": "test-key",
                                "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
                            },
                        )
                self.assertFalse(lock_path.exists())

    def test_build_chunks_records_plain_model_without_chunking_strategy(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            chunk = directory / "output/meeting.chunks/meeting.c001.m4a"

            def fake_split(*_args):
                chunk.parent.mkdir(parents=True, exist_ok=True)
                chunk.write_bytes(b"chunk")
                return [chunk], ["ffmpeg", "-i", str(source), str(chunk)]

            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.probe_duration", return_value=60.0
            ), mock.patch("transcribe._run_split_audio", side_effect=fake_split):
                manifest = transcribe.build_chunks(
                    source,
                    directory / "output",
                    transcribe.TARGET_SIZE_BYTES,
                    "th",
                    "gpt-transcribe",
            )
            self.assertEqual(manifest["api"]["model"], "gpt-transcribe")
            self.assertEqual(manifest["api"]["response_format"], "json")
            self.assertNotIn("chunking_strategy", manifest["api"])

    def test_resume_model_mismatch_leaves_manifest_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest_path = directory / "meeting.manifest.json"
            manifest = {
                "source": {"sha256": transcribe.sha256_file(source)},
                "api": {"language": "ja", "model": transcribe.DEFAULT_MODEL},
                "chunks": [],
            }
            transcribe.save_manifest(manifest_path, manifest)
            before = manifest_path.read_bytes()
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ) as process:
                with self.assertRaisesRegex(transcribe.TranscriptionError, "モデル設定"):
                    transcribe.run_long_audio(
                        source,
                        directory,
                        transcribe.TARGET_SIZE_BYTES,
                        False,
                        {"AZURE_FOUNDRY_ENDPOINT": "https://example.test", "AZURE_FOUNDRY_API_KEY": "key", "AZURE_FOUNDRY_DEPLOYMENT": "deployment"},
                        "ja",
                        "gpt-transcribe",
                    )
            process.assert_not_called()
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_old_manifest_without_model_is_default_model_compatible(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest = {
                "source": {"sha256": transcribe.sha256_file(source)},
                "api": {"language": "ja"},
                "chunks": [],
            }
            transcribe.save_manifest(directory / "meeting.manifest.json", manifest)
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ), mock.patch("transcribe.merge_chunk_results", return_value={"text": "done", "segments": []}), mock.patch(
                "transcribe.write_merged_outputs", return_value=(directory / "meeting.merged.json", directory / "meeting.transcript.md")
            ) as write_outputs:
                transcribe.run_long_audio(
                    source,
                    directory,
                    transcribe.TARGET_SIZE_BYTES,
                    False,
                    {"AZURE_FOUNDRY_ENDPOINT": "https://example.test", "AZURE_FOUNDRY_API_KEY": "key", "AZURE_FOUNDRY_DEPLOYMENT": "deployment"},
                )
            self.assertTrue(write_outputs.called)


if __name__ == "__main__":
    unittest.main()
