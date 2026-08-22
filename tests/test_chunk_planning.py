from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
from unittest import mock

import transcribe


class ChunkPlanningTests(unittest.TestCase):
    def test_default_target_is_twenty_megabytes(self):
        self.assertEqual(transcribe.TARGET_SIZE_BYTES, 20 * 1024 * 1024)

    def test_high_bitrate_plan(self):
        result = transcribe.plan_chunk_seconds(
            100 * 1024 * 1024, 600.0, transcribe.TARGET_SIZE_BYTES
        )
        self.assertEqual(result, 120)

    def test_low_bitrate_plan(self):
        result = transcribe.plan_chunk_seconds(
            20 * 1024 * 1024, 600.0, transcribe.TARGET_SIZE_BYTES
        )
        self.assertEqual(result, 600)

    def test_upper_clamp(self):
        result = transcribe.plan_chunk_seconds(
            1 * 1024 * 1024, 7200.0, transcribe.TARGET_SIZE_BYTES
        )
        self.assertEqual(result, transcribe.MAX_CHUNK_SECONDS)

    def test_lower_clamp(self):
        result = transcribe.plan_chunk_seconds(
            500 * 1024 * 1024, 60.0, transcribe.TARGET_SIZE_BYTES
        )
        self.assertEqual(result, transcribe.MIN_CHUNK_SECONDS)

    def test_zero_duration_is_an_error(self):
        with self.assertRaises(transcribe.TranscriptionError):
            transcribe.plan_chunk_seconds(100, 0.0, transcribe.TARGET_SIZE_BYTES)

    def test_oversize_chunk_reduces_target_and_splits_again(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "source.wav"
            source.write_bytes(b"source")
            calls = 0

            def fake_split(_source, chunk_dir, stem, ext, _seconds):
                nonlocal calls
                calls += 1
                chunk_dir.mkdir(parents=True, exist_ok=True)
                chunk = chunk_dir / f"{stem}.c001{ext}"
                with chunk.open("wb") as output:
                    output.truncate(
                        transcribe.MAX_FILE_SIZE + 1 if calls == 1 else 1024
                    )
                return [chunk], ["ffmpeg", "-i", str(source), str(chunk)]

            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.probe_duration", return_value=120.0
            ), mock.patch("transcribe._run_split_audio", side_effect=fake_split):
                manifest = transcribe.build_chunks(
                    source, directory / "output", transcribe.TARGET_SIZE_BYTES
                )
            self.assertEqual(calls, 2)
            self.assertEqual(manifest["split"]["attempt"], 2)
            self.assertEqual(
                manifest["split"]["target_size_bytes"],
                int(transcribe.TARGET_SIZE_BYTES * 0.8),
            )

    def test_oversize_chunks_after_maximum_attempts_are_an_error(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "source.wav"
            source.write_bytes(b"source")
            calls = 0

            def always_oversize(_source, chunk_dir, stem, ext, _seconds):
                nonlocal calls
                calls += 1
                chunk_dir.mkdir(parents=True, exist_ok=True)
                chunk = chunk_dir / f"{stem}.c001{ext}"
                with chunk.open("wb") as output:
                    output.truncate(transcribe.MAX_FILE_SIZE + 1)
                return [chunk], ["ffmpeg", "-i", str(source), str(chunk)]

            with mock.patch("transcribe.require_ffmpeg"), mock.patch(
                "transcribe.probe_duration", return_value=120.0
            ), mock.patch(
                "transcribe._run_split_audio", side_effect=always_oversize
            ):
                with self.assertRaises(transcribe.TranscriptionError):
                    transcribe.build_chunks(
                        source, directory / "output", transcribe.TARGET_SIZE_BYTES
                    )
            self.assertEqual(calls, transcribe.MAX_SPLIT_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
