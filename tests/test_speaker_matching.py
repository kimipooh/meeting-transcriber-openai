from __future__ import annotations

import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import speaker_matching
import evaluate_speaker_matching
import transcribe
from transcribe import TranscriptionError


class FakeEmbeddingProvider:
    def __init__(self, vectors: dict[str, list[float]]):
        self.vectors = vectors

    def embed(self, wav_path: Path) -> list[float]:
        return self.vectors[wav_path.stem.rsplit("-", 1)[0]]


class SpeakerMatchingTests(unittest.TestCase):
    def make_files(self, directory: Path, mapping: str, vectors: dict[str, list[float]]) -> tuple[Path, Path, Path, FakeEmbeddingProvider]:
        audio_dir = directory / "chunks"
        audio_dir.mkdir()
        chunks = []
        segments = []
        for index, speaker in enumerate(vectors, start=1):
            chunk = speaker.split("-", 1)[0]
            audio = audio_dir / f"{chunk}.m4a"
            if not audio.exists():
                audio.write_bytes(chunk.encode())
                chunks.append({"id": chunk, "audio_path": str(audio.relative_to(directory))})
            segments.append({"speaker": speaker, "chunk_start": 0, "chunk_end": 5})
        merged = directory / "meeting.merged.json"
        merged.write_text(json.dumps({"segments": segments}), encoding="utf-8")
        manifest = directory / "meeting.manifest.json"
        manifest.write_text(json.dumps({"chunks": chunks}), encoding="utf-8")
        speakers = directory / "meeting.speakers.txt"
        speakers.write_text(mapping, encoding="utf-8")
        return merged, manifest, speakers, FakeEmbeddingProvider(vectors)

    def run_matching(self, merged: Path, speakers: Path, manifest: Path, auto: float, suggest: float, provider: FakeEmbeddingProvider, margin: float = 0.10) -> None:
        with patch("speaker_matching.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")):
            speaker_matching.annotate_speaker_matches(merged, speakers, manifest, auto, suggest, margin, provider, TranscriptionError, lambda: None)

    @staticmethod
    def vector(similarity: float) -> list[float]:
        return [similarity, math.sqrt(1 - similarity * similarity)]

    def test_thresholds_and_human_reference(self):
        cases = ((0.59, "c002-A=\n"), (0.60, "# speaker-match: name=Alice reference=c001-A similarity=0.60\nc002-A=\n"), (0.74, "# speaker-match: name=Alice reference=c001-A similarity=0.74\nc002-A=\n"), (0.75, "# speaker-auto: name=Alice reference=c001-A similarity=0.75\nc002-A=Alice\n"), (0.91, "# speaker-auto: name=Alice reference=c001-A similarity=0.91\nc002-A=Alice\n"))
        for similarity, expected in cases:
            with self.subTest(similarity=similarity), tempfile.TemporaryDirectory() as temporary_dir:
                merged, manifest, speakers, provider = self.make_files(Path(temporary_dir), "c001-A=Alice\nc002-A=\n", {"c001-A": [1, 0], "c002-A": self.vector(similarity)})
                self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
                self.assertEqual(speakers.read_text(encoding="utf-8"), "c001-A=Alice\n" + expected)

    def test_human_auto_same_chunk_and_rerun_rules(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            merged, manifest, speakers, provider = self.make_files(Path(temporary_dir), "# user note\n# c001 = 00:00:00 - 00:00:10\nc001-A=Alice\nc001-B=Bob\n# speaker-auto: name=Alice reference=c001-A similarity=0.99\nc002-A=Alice\nc002-B=\n", {"c001-A": [1, 0], "c001-B": [0, 1], "c002-A": [1, 0], "c002-B": [1, 0]})
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            first = speakers.read_text(encoding="utf-8")
            self.assertIn("c001-B=Bob", first)
            self.assertIn("c002-A=Alice", first)
            self.assertIn("# speaker-auto: name=Alice reference=c001-A similarity=1.00\nc002-B=Alice", first)
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            self.assertEqual(first, speakers.read_text(encoding="utf-8"))
            self.assertIn("# user note\n# c001", first)

    def test_empty_candidates_only_suggest_across_chunks(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            merged, manifest, speakers, provider = self.make_files(Path(temporary_dir), "c001-A=\nc001-B=\nc002-A=\n", {"c001-A": [1, 0], "c001-B": [1, 0], "c002-A": [1, 0]})
            self.run_matching(merged, speakers, manifest, 0.85, 0.70, provider)
            content = speakers.read_text(encoding="utf-8")
            self.assertNotIn("candidate=c001-B", content)
            self.assertIn("candidate=c002-A", content)

    def test_auto_assigned_is_not_reused_as_reference(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            merged, manifest, speakers, provider = self.make_files(Path(temporary_dir), "c001-A=Alice\n# speaker-auto: name=Alice reference=c001-A similarity=1.00\nc002-A=Alice\nc003-A=\n", {"c001-A": [0, 1], "c002-A": [1, 0], "c003-A": [1, 0]})
            self.run_matching(merged, speakers, manifest, 0.85, 0.70, provider)
            self.assertNotIn("c003-A=Alice", speakers.read_text(encoding="utf-8"))

    def test_auto_assigned_provenance_is_unchanged_across_reruns(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            initial = (
                "c001-A=Alice\n"
                "# speaker-auto: name=Alice reference=c001-A similarity=0.95\n"
                "c002-A=Alice\n"
                "c003-A=\n"
            )
            merged, manifest, speakers, _ = self.make_files(
                directory, initial,
                {"c001-A": [1, 0], "c002-A": self.vector(0.75), "c003-A": [0, 1]},
            )
            for vector in (self.vector(0.75), self.vector(0.50), self.vector(0.75)):
                self.run_matching(
                    merged, speakers, manifest, 0.75, 0.60,
                    FakeEmbeddingProvider({"c001-A": [1, 0], "c002-A": vector, "c003-A": [0, 1]}),
                )
                content = speakers.read_text(encoding="utf-8")
                self.assertIn(
                    "# speaker-auto: name=Alice reference=c001-A similarity=0.95\nc002-A=Alice",
                    content,
                )
                c002 = next(row for row in speaker_matching.parse_speakers_file(speakers) if row.speaker_id == "c002-A")
                self.assertEqual(c002.classification, "auto_assigned")

    def test_top_two_scoring_and_margin_boundaries(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            mapping = "c001-A=Alice\nc002-A=Alice\nc003-A=Bob\nc004-A=\n"
            vectors = {speaker: [float(index)] for index, speaker in enumerate(("c001-A", "c002-A", "c003-A", "c004-A"), start=1)}
            merged, manifest, speakers, provider = self.make_files(directory, mapping, vectors)
            scores = {(4.0, 1.0): 0.90, (4.0, 2.0): 0.60, (4.0, 3.0): 0.65}
            def similarity(left, right):
                return scores.get((left[0], right[0]), scores.get((right[0], left[0]), 0.0))
            with patch("speaker_matching.cosine_similarity", side_effect=similarity):
                self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider, 0.10)
            content = speakers.read_text(encoding="utf-8")
            self.assertIn("# speaker-auto: name=Alice reference=c001-A similarity=0.75\nc004-A=Alice", content)

        for best_score, auto in ((0.80, True), (0.799, False)):
            with self.subTest(best_score=best_score), tempfile.TemporaryDirectory() as temporary_dir:
                directory = Path(temporary_dir)
                mapping = "c001-A=Alice\nc002-A=Bob\nc003-A=\n"
                vectors = {speaker: [float(index)] for index, speaker in enumerate(("c001-A", "c002-A", "c003-A"), start=1)}
                merged, manifest, speakers, provider = self.make_files(directory, mapping, vectors)
                scores = {(3.0, 1.0): best_score, (3.0, 2.0): 0.70}
                with patch("speaker_matching.cosine_similarity", side_effect=lambda left, right: scores.get((left[0], right[0]), scores.get((right[0], left[0]), 0.0))):
                    self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider, 0.10)
                content = speakers.read_text(encoding="utf-8")
                self.assertEqual("# speaker-auto:" in content, auto)
                self.assertIn(f"similarity={best_score:.2f}", content)

    def test_short_segment_packing_and_insufficient_leftover(self):
        payload = {"segments": [
            {"speaker": "c001-A", "chunk_start": 0, "chunk_end": 3},
            {"speaker": "c001-A", "chunk_start": 10, "chunk_end": 13.2},
            {"speaker": "c001-B", "chunk_start": 3, "chunk_end": 9},
            {"speaker": "c002-A", "chunk_start": 0, "chunk_end": 2},
            {"speaker": "c002-A", "chunk_start": 5, "chunk_end": 8},
        ]}
        samples = speaker_matching._samples(payload, {"c001-A", "c001-B", "c002-A"})
        self.assertEqual(samples["c001-A"], [[(0.0, 3.0), (10.0, 13.2)]])
        self.assertEqual(samples["c001-B"], [[(3.0, 9.0)]])
        self.assertNotIn("c002-A", samples)

    def test_multi_range_extracts_individually_and_discards_failed_sample(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "c001.m4a"
            audio.write_bytes(b"audio")
            provider = FakeEmbeddingProvider({"c001-A": [1, 0]})
            commands = []
            def run(command, **_kwargs):
                commands.append(command)
                return SimpleNamespace(returncode=1 if command[command.index("-ss") + 1] == "5" else 0, stderr="")
            with patch("speaker_matching.subprocess.run", side_effect=run):
                result = speaker_matching._extract_embeddings({"c001-A": [[(0, 3), (5, 9)]]}, {"c001": audio}, provider, TranscriptionError)
            self.assertEqual(result, {})
            self.assertEqual(len(commands), 2)
            self.assertTrue(all("-ss" in command and "-to" in command for command in commands))

    def test_packed_sample_concat_file_has_one_real_line_per_target_range(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "c001.m4a"
            audio.write_bytes(b"audio")
            payload = {"segments": [
                {"speaker": "c001-A", "chunk_start": 0, "chunk_end": 3},
                {"speaker": "c001-B", "chunk_start": 3, "chunk_end": 9},
                {"speaker": "c001-A", "chunk_start": 10, "chunk_end": 13.2},
            ]}
            samples = speaker_matching._samples(payload, {"c001-A", "c001-B"})
            calls, concat_contents = [], []
            def run(command, **_kwargs):
                calls.append(command)
                if "concat" in command:
                    concat_contents.append(Path(command[command.index("-i") + 1]).read_text(encoding="utf-8"))
                return SimpleNamespace(returncode=0, stderr="")
            with patch("speaker_matching.subprocess.run", side_effect=run):
                embeddings = speaker_matching._extract_embeddings(
                    {"c001-A": samples["c001-A"]}, {"c001": audio},
                    FakeEmbeddingProvider({"c001-A": [1, 0]}), TranscriptionError,
                )
            self.assertEqual(embeddings, {"c001-A": [1.0, 0.0]})
            self.assertEqual(len(calls), 3)
            extract_calls = [command for command in calls if "concat" not in command]
            self.assertEqual([(float(command[command.index("-ss") + 1]), float(command[command.index("-to") + 1])) for command in extract_calls], [(0.0, 3.0), (10.0, 13.2)])
            self.assertEqual(len(concat_contents), 1)
            entries = concat_contents[0].splitlines()
            self.assertEqual(len(entries), 2)
            self.assertTrue(all(entry.startswith("file '") and entry.endswith(".wav'") for entry in entries))
            self.assertTrue(all("\\" not in entry for entry in entries))

    def test_embedding_error_class_propagates(self):
        class BrokenProvider:
            def embed(self, _wav_path):
                raise TranscriptionError("embedding failed")
        with tempfile.TemporaryDirectory() as temporary_dir:
            audio = Path(temporary_dir) / "c001.m4a"
            audio.write_bytes(b"audio")
            with patch("speaker_matching.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")):
                with self.assertRaisesRegex(TranscriptionError, "embedding failed"):
                    speaker_matching._extract_embeddings({"c001-A": [[(0, 5)]]}, {"c001": audio}, BrokenProvider(), TranscriptionError)

    def test_auto_assigned_candidate_is_not_a_peer_target_in_same_run(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged, manifest, speakers, provider = self.make_files(
                directory, "c001-A=Alice\nc002-A=\nc003-A=\n",
                {"c001-A": [1], "c002-A": [2], "c003-A": [3]},
            )
            scores = {(2.0, 1.0): 0.90, (3.0, 1.0): 0.50, (3.0, 2.0): 0.90}
            with patch("speaker_matching.cosine_similarity", side_effect=lambda left, right: scores.get((left[0], right[0]), scores.get((right[0], left[0]), 0.0))):
                self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            content = speakers.read_text(encoding="utf-8")
            self.assertIn("c002-A=Alice", content)
            self.assertNotIn("candidate=c002-A", content)

    def test_recommended_threshold_is_derived_from_sweep(self):
        sweep = [
            {"threshold": 0.60, "f1": 0.80},
            {"threshold": 0.70, "f1": 0.90},
            {"threshold": 0.80, "f1": 0.90},
        ]
        self.assertEqual(evaluate_speaker_matching._recommended_threshold(sweep), 0.70)

    def test_threshold_sweep_records_f1(self):
        rows = evaluate_speaker_matching._threshold_rows(
            [{"similarity": 0.80}], [{"similarity": 0.70}], [0.75]
        )
        self.assertEqual(rows[0]["precision"], 1.0)
        self.assertEqual(rows[0]["recall"], 1.0)
        self.assertEqual(rows[0]["f1"], 1.0)

    def test_peer_fallback_and_name_peer_order_and_auto_suppression(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged, manifest, speakers, provider = self.make_files(directory, "c001-A=Alice\nc002-A=\nc003-A=\n", {"c001-A": [0, 1], "c002-A": [1, 0], "c003-A": [1, 0]})
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            self.assertIn("candidate=c003-A", speakers.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged, manifest, speakers, provider = self.make_files(directory, "c001-A=Alice\nc002-A=\nc003-A=\n", {"c001-A": [1, 0], "c002-A": self.vector(0.70), "c003-A": self.vector(0.70)})
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            content = speakers.read_text(encoding="utf-8")
            self.assertLess(content.index("name=Alice"), content.index("candidate=c003-A"))
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged, manifest, speakers, provider = self.make_files(directory, "c001-A=Alice\nc002-A=\nc003-A=\n", {"c001-A": [1, 0], "c002-A": [1, 0], "c003-A": [1, 0]})
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            content = speakers.read_text(encoding="utf-8")
            self.assertIn("c002-A=Alice", content)
            self.assertNotIn("candidate=", content)

    def test_auto_margin_cli_validation(self):
        with self.assertRaises(SystemExit):
            transcribe.parse_args(["meeting.merged.json", "--speaker-auto-margin", "0.10"])
        with self.assertRaises(SystemExit):
            transcribe.parse_args(["meeting.merged.json", "--annotate-speaker-matches", "map.txt", "--speaker-auto-margin", "1.01"])

    def test_embedding_provider_uses_loaded_audio_tensor_batch(self):
        provider = object.__new__(speaker_matching.SpeechBrainEmbeddingProvider)
        provider._error_class = TranscriptionError
        provider._classifier = Mock()
        waveform = Mock()
        batch = Mock()
        relative_length = Mock()
        embedding = Mock()
        waveform.unsqueeze.return_value = batch
        provider._classifier.load_audio.return_value = waveform
        provider._classifier.encode_batch.return_value = embedding
        embedding.squeeze.return_value.detach.return_value.cpu.return_value.tolist.return_value = [0.1, 0.2]
        torch_module = Mock()
        torch_module.tensor.return_value = relative_length
        with patch.dict(sys.modules, {"torch": torch_module}):
            self.assertEqual(provider.embed(Path("sample.wav")), [0.1, 0.2])
        provider._classifier.load_audio.assert_called_once_with("sample.wav")
        waveform.unsqueeze.assert_called_once_with(0)
        torch_module.tensor.assert_called_once_with([1.0])
        provider._classifier.encode_batch.assert_called_once_with(batch, relative_length)

    def test_annotate_finds_manifest_beside_input_when_output_dir_differs(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            input_dir = directory / "input"
            output_dir = directory / "output"
            input_dir.mkdir()
            merged = input_dir / "meeting.merged.json"
            manifest = input_dir / "meeting.manifest.json"
            speakers = input_dir / "meeting.speakers.txt"
            merged.write_text(json.dumps({"segments": []}), encoding="utf-8")
            manifest.write_text(json.dumps({"chunks": []}), encoding="utf-8")
            speakers.write_text("c001-A=\n", encoding="utf-8")
            with patch("speaker_matching.annotate_speaker_matches") as annotate:
                result = transcribe.main([
                    str(merged), "--annotate-speaker-matches", str(speakers),
                    "--output-dir", str(output_dir),
                ])
            self.assertEqual(result, 0)
            self.assertEqual(annotate.call_args.args[2], manifest)

    def test_preserves_immutable_inputs(self):
        with tempfile.TemporaryDirectory() as temporary_dir:
            directory = Path(temporary_dir)
            merged, manifest, speakers, provider = self.make_files(directory, "c001-A=Alice\nc002-A=\n", {"c001-A": [1, 0], "c002-A": [1, 0]})
            tracked = [merged, manifest, *(directory / "chunks").iterdir()]
            before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
            self.run_matching(merged, speakers, manifest, 0.75, 0.60, provider)
            self.assertEqual(before, {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked})

    def test_missing_optional_dependency_is_clear_error(self):
        with patch.dict(sys.modules, {"speechbrain": None, "speechbrain.inference": None, "speechbrain.inference.speaker": None}):
            with self.assertRaisesRegex(TranscriptionError, "requirements-speakers.txt"):
                speaker_matching.SpeechBrainEmbeddingProvider(TranscriptionError)


if __name__ == "__main__":
    unittest.main()
