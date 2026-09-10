from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import transcribe


CONFIG = {
    "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
    "AZURE_FOUNDRY_API_KEY": "test-key",
    "AZURE_FOUNDRY_DEPLOYMENT": "test-deployment",
}


class FakeResponse:
    status_code = 200
    content = b'{"text":"test transcript"}'
    text = content.decode()

    def json(self):
        return {"text": "test transcript"}


class MultilingualTests(unittest.TestCase):
    def test_post_transcription_default_data_is_v120_compatible(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            with mock.patch("transcribe.requests.post", return_value=FakeResponse()) as post:
                transcribe.post_transcription(audio, CONFIG)
            self.assertEqual(
                post.call_args.kwargs["data"],
                {
                    "model": "gpt-4o-transcribe-diarize",
                    "language": "ja",
                    "response_format": "diarized_json",
                    "chunking_strategy": "auto",
                },
            )

    def test_post_transcription_omits_prompt_when_not_given(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            with mock.patch("transcribe.requests.post", return_value=FakeResponse()) as post:
                transcribe.post_transcription(audio, CONFIG)
            self.assertNotIn("prompt", post.call_args.kwargs["data"])

    def test_post_transcription_sends_prompt(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            prompt = "Important Thai terms:\nวัด"
            with mock.patch("transcribe.requests.post", return_value=FakeResponse()) as post:
                transcribe.post_transcription(audio, CONFIG, prompt=prompt)
            self.assertEqual(
                post.call_args.kwargs["data"],
                {
                    "model": "gpt-4o-transcribe-diarize",
                    "language": "ja",
                    "response_format": "diarized_json",
                    "chunking_strategy": "auto",
                    "prompt": prompt,
                },
            )

    def test_post_transcription_uses_requested_language(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            for language in ("th", "lo"):
                with self.subTest(language=language), mock.patch(
                    "transcribe.requests.post", return_value=FakeResponse()
                ) as post:
                    transcribe.post_transcription(audio, CONFIG, language=language)
                self.assertEqual(post.call_args.kwargs["data"]["language"], language)

    def test_post_transcription_gpt_transcribe_uses_plain_payload(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            with mock.patch("transcribe.requests.post", return_value=FakeResponse()) as post:
                transcribe.post_transcription(
                    audio, CONFIG, language="th", model="gpt-transcribe"
                )
            self.assertEqual(
                post.call_args.kwargs["data"],
                {"model": "gpt-transcribe", "language": "th", "response_format": "json"},
            )

    def test_post_transcription_auto_detection_omits_language_fields(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            prompt = (
                "The audio is in Lao. Transcribe the speech in the original Lao "
                "language using Lao script."
            )
            with mock.patch("transcribe.requests.post", return_value=FakeResponse()) as post:
                transcribe.post_transcription(
                    audio,
                    CONFIG,
                    language=None,
                    model="gpt-transcribe",
                    prompt=prompt,
                )
            data = post.call_args.kwargs["data"]
            self.assertNotIn("language", data)
            self.assertNotIn("languages", data)
            self.assertNotIn("languages[]", data)
            self.assertEqual(data["prompt"], prompt)
            self.assertEqual(data["model"], "gpt-transcribe")

    def test_parse_args_rejects_invalid_model_and_model_with_post_processing(self):
        with self.assertRaises(SystemExit):
            transcribe.parse_args(["meeting.m4a", "--model", "unknown"])
        with self.assertRaises(SystemExit):
            transcribe.parse_args(
                ["meeting.raw.json", "--export-speakers", "--model", "gpt-transcribe"]
            )

    def test_parse_args_rejects_incompatible_prompt_options(self):
        cases = (
            ["meeting.m4a", "--prompt", "x", "--prompt-file", "y"],
            ["meeting.m4a", "--prompt", "x", "--auto-split"],
            ["meeting.m4a", "--prompt", "   "],
            ["meeting.raw.json", "--prompt", "x", "--export-speakers"],
        )
        for arguments in cases:
            with self.subTest(arguments=arguments), self.assertRaises(SystemExit):
                transcribe.parse_args(arguments)

    def test_parse_args_language_modes_and_invalid_combinations(self):
        args = transcribe.parse_args(
            ["meeting.m4a", "--model", "gpt-transcribe", "--auto-detect-language"]
        )
        self.assertIsNone(args.language)
        self.assertTrue(args.auto_detect_language)
        cases = (
            ["meeting.m4a", "--language", "lo", "--auto-detect-language"],
            ["meeting.m4a", "--auto-detect-language"],
        )
        for arguments in cases:
            with self.subTest(arguments=arguments), self.assertRaises(SystemExit):
                transcribe.parse_args(arguments)

    def test_load_config_uses_model_specific_deployment_variable(self):
        environment = {
            "AZURE_FOUNDRY_ENDPOINT": "https://example.test",
            "AZURE_FOUNDRY_API_KEY": "test-key",
            "AZURE_FOUNDRY_DEPLOYMENT": "diarize-deployment",
            "AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT": "plain-deployment",
        }
        with mock.patch("transcribe.PROJECT_ROOT", Path("/unused")), mock.patch(
            "transcribe.load_dotenv"
        ), mock.patch("transcribe.Path.is_file", return_value=True), mock.patch.dict(
            "os.environ", environment, clear=True
        ):
            self.assertEqual(
                transcribe.load_config("gpt-transcribe")["AZURE_FOUNDRY_DEPLOYMENT"],
                "plain-deployment",
            )
            del os.environ["AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT"]
            with self.assertRaisesRegex(
                transcribe.TranscriptionError, "AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT"
            ):
                transcribe.load_config("gpt-transcribe")

    def test_parse_args_rejects_invalid_language_codes(self):
        for language in ("JA", "j", "jpn", "j1", ""):
            with self.subTest(language=language), self.assertRaises(SystemExit):
                transcribe.parse_args(["meeting.m4a", "--language", language])

    def test_parse_args_rejects_language_with_post_processing_modes(self):
        cases = (
            ["meeting.raw.json", "--export-speakers", "--language", "th"],
            ["meeting.raw.json", "--speaker-map", "map.txt", "--language=th"],
            ["meeting.merged.json", "--annotate-speaker-matches", "map.txt", "--language", "th"],
        )
        for arguments in cases:
            with self.subTest(arguments=arguments), self.assertRaises(SystemExit):
                transcribe.parse_args(arguments)

    def test_build_chunks_records_language(self):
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
                    source, directory / "output", transcribe.TARGET_SIZE_BYTES, "lo"
                )
            self.assertEqual(manifest["api"]["language"], "lo")
            self.assertEqual(manifest["api"]["language_mode"], "single")

    def test_build_chunks_records_auto_language_detection(self):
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
                    None,
                    "gpt-transcribe",
                )
            self.assertEqual(manifest["api"]["language_mode"], "auto")
            self.assertNotIn("language", manifest["api"])

    def test_resume_language_mismatch_leaves_manifest_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest_path = directory / "meeting.manifest.json"
            manifest = {
                "source": {"sha256": transcribe.sha256_file(source)},
                "api": {"language": "ja"},
                "updated_at": "unchanged",
                "chunks": [],
            }
            transcribe.save_manifest(manifest_path, manifest)
            before = manifest_path.read_bytes()
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ) as process:
                with self.assertRaisesRegex(transcribe.TranscriptionError, "言語設定"):
                    transcribe.run_long_audio(
                        source, directory, transcribe.TARGET_SIZE_BYTES, False, CONFIG, "lo"
                    )
            process.assert_not_called()
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_resume_same_language_processes_normally(self):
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
            merged = {"text": "done", "segments": []}
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ) as process, mock.patch(
                "transcribe.merge_chunk_results", return_value=merged
            ), mock.patch("transcribe.write_merged_outputs", return_value=(
                directory / "meeting.merged.json", directory / "meeting.transcript.md"
            )):
                result = transcribe.run_long_audio(
                    source, directory, transcribe.TARGET_SIZE_BYTES, False, CONFIG, "ja"
                )
            self.assertIsNotNone(result)
            process.assert_called_once()

    def test_resume_auto_language_mode_processes_normally(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "meeting.m4a"
            source.write_bytes(b"source")
            manifest = {
                "source": {"sha256": transcribe.sha256_file(source)},
                "api": {"language_mode": "auto", "model": "gpt-transcribe"},
                "chunks": [],
            }
            transcribe.save_manifest(directory / "meeting.manifest.json", manifest)
            merged = {"text": "done", "segments": []}
            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.process_chunks"
            ) as process, mock.patch(
                "transcribe.merge_chunk_results", return_value=merged
            ), mock.patch("transcribe.write_merged_outputs", return_value=(
                directory / "meeting.merged.json", directory / "meeting.transcript.md"
            )):
                result = transcribe.run_long_audio(
                    source,
                    directory,
                    transcribe.TARGET_SIZE_BYTES,
                    False,
                    CONFIG,
                    None,
                    "gpt-transcribe",
                )
            self.assertIsNotNone(result)
            process.assert_called_once()

    def test_process_chunks_uses_manifest_language_without_new_parameter(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.chunks/meeting.c001.m4a"
            audio.parent.mkdir()
            audio.write_bytes(b"audio")
            manifest_path = directory / "meeting.manifest.json"
            manifest = {
                "source": {"sha256": "source-sha"},
                "api": {"language": "th"},
                "chunks": [{
                    "index": 1, "id": "c001", "audio_path": str(audio.relative_to(directory)),
                    "audio_sha256": transcribe.sha256_file(audio),
                    "raw_json_path": "meeting.chunks/meeting.c001.raw.json",
                    "offset_seconds": 0, "duration_seconds": 1, "status": "pending",
                    "started_at": None, "completed_at": None, "attempts": 0, "error": None,
                }],
            }
            transcribe.save_manifest(manifest_path, manifest)
            with mock.patch(
                "transcribe.post_transcription", return_value=(b'{"text":"done"}', {"text": "done"})
            ) as post:
                transcribe.process_chunks(manifest_path, manifest, "source-sha", CONFIG)
            self.assertEqual(post.call_args.kwargs["language"], "th")

    def test_process_chunks_uses_auto_language_mode(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.chunks/meeting.c001.m4a"
            audio.parent.mkdir()
            audio.write_bytes(b"audio")
            manifest_path = directory / "meeting.manifest.json"
            manifest = {
                "source": {"sha256": "source-sha"},
                "api": {"language_mode": "auto", "model": "gpt-transcribe"},
                "chunks": [{
                    "index": 1, "id": "c001", "audio_path": str(audio.relative_to(directory)),
                    "audio_sha256": transcribe.sha256_file(audio),
                    "raw_json_path": "meeting.chunks/meeting.c001.raw.json",
                    "offset_seconds": 0, "duration_seconds": 1, "status": "pending",
                    "started_at": None, "completed_at": None, "attempts": 0, "error": None,
                }],
            }
            transcribe.save_manifest(manifest_path, manifest)
            with mock.patch(
                "transcribe.post_transcription", return_value=(b'{"text":"done"}', {"text": "done"})
            ) as post:
                transcribe.process_chunks(manifest_path, manifest, "source-sha", CONFIG)
            self.assertIsNone(post.call_args.kwargs["language"])
            self.assertEqual(post.call_args.kwargs["model"], "gpt-transcribe")

    def test_single_file_metadata_has_expected_content_and_no_bom(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.m4a"
            audio.write_bytes(b"audio")
            with mock.patch(
                "transcribe.post_transcription",
                return_value=(
                    json.dumps({"text": "ไทย"}, ensure_ascii=False).encode("utf-8"),
                    {"text": "ไทย"},
                ),
            ):
                raw_path, markdown_path = transcribe.transcribe(audio, CONFIG, directory, "th")
            metadata_path = directory / "meeting.meta.json"
            self.assertFalse(metadata_path.read_bytes().startswith(b"\xef\xbb\xbf"))
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            self.assertEqual(metadata["api"]["language"], "th")
            self.assertEqual(metadata["api"]["model"], transcribe.MODEL)
            self.assertEqual(metadata["api"]["api_version"], transcribe.API_VERSION)
            self.assertEqual(metadata["input"]["name"], "meeting.m4a")
            self.assertEqual(metadata["input"]["sha256"], transcribe.sha256_file(audio))
            self.assertEqual(metadata["outputs"]["raw_json"], raw_path.name)
            self.assertEqual(metadata["outputs"]["transcript_markdown"], markdown_path.name)
            self.assertIn("ไทย", markdown_path.read_text(encoding="utf-8-sig"))

    def test_write_transcription_metadata_records_prompt_only_when_given(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.m4a"
            raw_path = directory / "meeting.raw.json"
            markdown_path = directory / "meeting.transcript.md"
            audio.write_bytes(b"audio")
            transcribe.write_transcription_metadata(
                audio, directory, "th", transcribe.DEFAULT_MODEL, raw_path, markdown_path
            )
            metadata_path = directory / "meeting.meta.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            self.assertNotIn("prompt", metadata["api"])
            prompt = "Important Thai terms:\nวัด"
            transcribe.write_transcription_metadata(
                audio,
                directory,
                "th",
                transcribe.DEFAULT_MODEL,
                raw_path,
                markdown_path,
                prompt=prompt,
            )
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            self.assertEqual(metadata["api"]["prompt"], prompt)

    def test_write_transcription_metadata_records_auto_language_mode(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.m4a"
            raw_path = directory / "meeting.raw.json"
            markdown_path = directory / "meeting.transcript.md"
            audio.write_bytes(b"audio")
            transcribe.write_transcription_metadata(
                audio,
                directory,
                None,
                "gpt-transcribe",
                raw_path,
                markdown_path,
                prompt="Lao prompt",
            )
            metadata = json.loads(
                (directory / "meeting.meta.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["api"]["language_mode"], "auto")
            self.assertNotIn("language", metadata["api"])
            self.assertEqual(metadata["api"]["prompt"], "Lao prompt")

    def test_plain_transcription_writes_plain_markdown_and_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            audio = directory / "meeting.m4a"
            audio.write_bytes(b"audio")
            payload = {"segments": [{"start": 2, "text": "สวัสดี"}]}
            with mock.patch(
                "transcribe.post_transcription",
                return_value=(json.dumps(payload, ensure_ascii=False).encode(), payload),
            ):
                _, markdown_path = transcribe.transcribe(
                    audio, CONFIG, directory, "th", "gpt-transcribe"
                )
            markdown = markdown_path.read_text(encoding="utf-8-sig")
            self.assertIn("## 00:00:02", markdown)
            self.assertIn("สวัสดี", markdown)
            self.assertNotIn("speaker", markdown.lower())
            metadata = json.loads((directory / "meeting.meta.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["schema_version"], 2)
            self.assertEqual(metadata["api"]["model"], "gpt-transcribe")
            self.assertFalse(metadata["api"]["diarization_available"])
            self.assertIn("executed_at", metadata)
            self.assertNotIn("chunking_strategy", metadata["api"])

    def test_plain_raw_json_rejects_speaker_post_processing(self):
        payload = {"text": "สวัสดี"}
        with self.assertRaisesRegex(transcribe.TranscriptionError, "speaker segment"):
            transcribe.speaker_ids(payload)

    def test_post_processing_modes_do_not_write_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            raw_path = directory / "meeting.raw.json"
            raw_path.write_text('{"segments":[{"speaker":"A","text":"test"}]}', encoding="utf-8")
            map_path = directory / "meeting.speakers.txt"
            map_path.write_text("A=Alice\n", encoding="utf-8")
            merged_path = directory / "meeting.merged.json"
            merged_path.write_text('{"segments":[]}', encoding="utf-8")
            manifest_path = directory / "meeting.manifest.json"
            manifest_path.write_text("{}", encoding="utf-8")
            self.assertEqual(
                transcribe.main([str(raw_path), "--output-dir", str(directory), "--export-speakers"]), 0
            )
            self.assertEqual(
                transcribe.main([
                    str(raw_path), "--output-dir", str(directory), "--speaker-map", str(map_path)
                ]),
                0,
            )
            with mock.patch("speaker_matching.annotate_speaker_matches"):
                self.assertEqual(
                    transcribe.main([str(merged_path), "--annotate-speaker-matches", str(map_path)]), 0
                )
            self.assertFalse((directory / "meeting.meta.json").exists())

    def test_multilingual_segments_round_trip_as_utf8(self):
        payload = {"segments": [
            {"start": 0, "speaker": "A", "text": "ສະບາຍດີ"},
            {"start": 1, "speaker": "B", "text": "สวัสดี"},
            {"start": 2, "speaker": "A", "text": "Xin chào"},
            {"start": 3, "speaker": "B", "text": "こんにちは"},
        ]}
        markdown = transcribe.markdown_from_response(payload, "meeting.m4a")
        self.assertEqual(markdown.encode("utf-8").decode("utf-8"), markdown)
        for text in ("ສະບາຍດີ", "สวัสดี", "Xin chào", "こんにちは"):
            self.assertIn(text, markdown)

    def test_unverified_language_notice_only_for_non_ja_audio_processing(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "meeting.m4a"
            audio.write_bytes(b"audio")
            with mock.patch("transcribe.load_config", return_value=CONFIG), mock.patch(
                "transcribe.transcribe", return_value=(Path("raw"), Path("markdown"))
            ), mock.patch("sys.stdout") as stdout:
                self.assertEqual(transcribe.main([str(audio)]), 0)
                default_output = "".join(call.args[0] for call in stdout.write.call_args_list)
            self.assertNotIn("情報: --language", default_output)
            with mock.patch("transcribe.load_config", return_value=CONFIG), mock.patch(
                "transcribe.transcribe", return_value=(Path("raw"), Path("markdown"))
            ), mock.patch("sys.stdout") as stdout:
                self.assertEqual(transcribe.main([str(audio), "--language", "th"]), 0)
                thai_output = "".join(call.args[0] for call in stdout.write.call_args_list)
            self.assertIn(
                "情報: --model gpt-4o-transcribe-diarize で --language th", thai_output
            )


if __name__ == "__main__":
    unittest.main()
