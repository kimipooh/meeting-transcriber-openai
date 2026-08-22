from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import transcribe


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"),
    "ffmpeg and ffprobe are required",
)
class FfmpegSplitTests(unittest.TestCase):
    def test_synthetic_audio_real_split_probe_and_offsets(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            source = directory / "synthetic.wav"
            generated = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=600",
                    "-c:a",
                    "pcm_s16le",
                    str(source),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            self.assertGreater(source.stat().st_size, transcribe.MAX_FILE_SIZE)

            output_dir = directory / "results"
            manifest = transcribe.build_chunks(
                source, output_dir, transcribe.TARGET_SIZE_BYTES
            )
            self.assertEqual(manifest["schema_version"], 1)
            self.assertEqual(manifest["split"]["mode"], "time")
            self.assertEqual(manifest["split"]["codec"], "copy")
            self.assertEqual(manifest["split"]["target_size_bytes"], 20 * 1024 * 1024)
            self.assertEqual(manifest["split"]["max_size_bytes"], 25 * 1024 * 1024)
            command = manifest["split"]["command"]
            self.assertEqual(command[0], "ffmpeg")
            self.assertFalse(Path(command[command.index("-i") + 1]).is_absolute())
            self.assertFalse(Path(command[-1]).is_absolute())
            manifest_text = str(manifest).lower()
            self.assertNotIn("endpoint", manifest_text)
            self.assertNotIn("deployment", manifest_text)
            self.assertNotIn("api_key", manifest_text)
            chunks = manifest["chunks"]
            self.assertGreater(len(chunks), 1)
            self.assertAlmostEqual(manifest["source"]["duration_seconds"], 600.0, places=1)
            for index, chunk in enumerate(chunks):
                audio_path = output_dir / chunk["audio_path"]
                self.assertTrue(audio_path.is_file())
                self.assertLessEqual(audio_path.stat().st_size, transcribe.MAX_FILE_SIZE)
                self.assertGreater(chunk["duration_seconds"], 0)
                if index == 0:
                    self.assertEqual(chunk["offset_seconds"], 0.0)
                else:
                    previous = chunks[index - 1]
                    self.assertAlmostEqual(
                        chunk["offset_seconds"],
                        previous["offset_seconds"] + previous["duration_seconds"],
                        places=6,
                    )
            self.assertAlmostEqual(
                sum(chunk["duration_seconds"] for chunk in chunks), 600.0, places=1
            )


if __name__ == "__main__":
    unittest.main()
