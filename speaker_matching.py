"""Local, assisted speaker matching for merged chunk transcripts."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence


SPEAKER_SAMPLE_MIN_SECONDS = 4.0
SPEAKER_SAMPLE_GROUP_TARGET_SECONDS = 6.0
SPEAKER_SAMPLE_MAX_COUNT = 3
SPEAKER_SAMPLE_MAX_TOTAL_SECONDS = 20.0
SPEAKER_SCORE_TOP_N = 2
SPEAKER_AUTO_MARGIN = 0.10


class EmbeddingProvider(Protocol):
    def embed(self, wav_path: Path) -> Sequence[float]: ...


class SpeechBrainEmbeddingProvider:
    """Lazy CPU-only SpeechBrain ECAPA-TDNN embedding provider."""

    def __init__(self, error_class: type[Exception] = RuntimeError) -> None:
        self._error_class = error_class
        try:
            from speechbrain.inference.speaker import EncoderClassifier

            self._classifier = EncoderClassifier.from_hparams(
                source="speechbrain/spkrec-ecapa-voxceleb", run_opts={"device": "cpu"}
            )
        except ImportError as exc:
            raise error_class(
                "speaker matchingには `pip install -r requirements-speakers.txt` を実行してください。"
            ) from exc
        except Exception as exc:
            raise error_class(f"SpeechBrainモデルの読み込みに失敗しました: {exc}") from exc

    def embed(self, wav_path: Path) -> Sequence[float]:
        try:
            import torch

            waveform = self._classifier.load_audio(str(wav_path))
            batch = waveform.unsqueeze(0)
            relative_length = torch.tensor([1.0])
            embedding = self._classifier.encode_batch(batch, relative_length)
            return embedding.squeeze().detach().cpu().tolist()
        except Exception as exc:
            raise self._error_class(f"SpeechBrain埋め込み計算に失敗しました: {exc}") from exc


@dataclass
class MappingLine:
    raw: str
    kind: str
    speaker_id: str = ""
    name: str = ""
    classification: str = ""
    generated_comments: list[str] | None = None


def _line_kind(line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return "blank"
    if stripped.startswith("# speaker-auto:") or stripped.startswith("# speaker-match:"):
        return "tool_comment"
    if stripped.startswith("#"):
        if stripped.startswith("# c") and " = " in stripped:
            return "chunk_range_header"
        return "user_comment"
    return "mapping" if "=" in line else "other"


def parse_speakers_file(path: Path, error_class: type[Exception] = RuntimeError) -> list[MappingLine]:
    try:
        source_lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        raise error_class(f"speaker mapを読み込めません: {path}: {exc}") from exc
    rows: list[MappingLine] = []
    prior_comments: list[str] = []
    for raw in source_lines:
        kind = _line_kind(raw)
        if kind == "mapping":
            speaker_id, name = (part.strip() for part in raw.split("=", 1))
            has_auto = any(comment.strip().startswith("# speaker-auto:") for comment in prior_comments)
            classification = "empty" if not name else ("auto_assigned" if has_auto else "human_confirmed")
            rows.append(MappingLine(raw, kind, speaker_id, name, classification))
            prior_comments = []
        else:
            rows.append(MappingLine(raw, kind))
            if kind in ("tool_comment", "user_comment", "chunk_range_header"):
                prior_comments.append(raw)
            else:
                prior_comments = []
    return rows


def _number(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    return result if math.isfinite(result) else 0.0


def _samples(payload: Any, speaker_ids: set[str]) -> dict[str, list[list[tuple[float, float]]]]:
    selected: dict[str, list[tuple[float, float, float]]] = {speaker: [] for speaker in speaker_ids}
    segments = payload.get("segments", []) if isinstance(payload, dict) else []
    for segment in segments if isinstance(segments, list) else []:
        if not isinstance(segment, dict):
            continue
        speaker = str(segment.get("speaker", ""))
        if speaker not in selected:
            continue
        start, end = _number(segment.get("chunk_start")), _number(segment.get("chunk_end"))
        duration = end - start
        if duration > 0:
            selected[speaker].append((duration, start, end))
    result: dict[str, list[list[tuple[float, float]]]] = {}
    for speaker, entries in selected.items():
        samples: list[list[tuple[float, float]]] = []
        total = 0.0
        group: list[tuple[float, float]] = []
        group_duration = 0.0
        for duration, start, end in sorted(entries, reverse=True):
            if len(samples) >= SPEAKER_SAMPLE_MAX_COUNT or total >= SPEAKER_SAMPLE_MAX_TOTAL_SECONDS:
                break
            if duration >= SPEAKER_SAMPLE_MIN_SECONDS:
                if total + duration > SPEAKER_SAMPLE_MAX_TOTAL_SECONDS:
                    continue
                samples.append([(start, end)])
                total += duration
                continue
            group.append((start, end))
            group_duration += duration
            if group_duration >= SPEAKER_SAMPLE_GROUP_TARGET_SECONDS:
                if total + group_duration <= SPEAKER_SAMPLE_MAX_TOTAL_SECONDS:
                    samples.append(sorted(group))
                    total += group_duration
                group = []
                group_duration = 0.0
        if (
            group
            and group_duration >= SPEAKER_SAMPLE_GROUP_TARGET_SECONDS
            and len(samples) < SPEAKER_SAMPLE_MAX_COUNT
            and total + group_duration <= SPEAKER_SAMPLE_MAX_TOTAL_SECONDS
        ):
            samples.append(sorted(group))
        if samples:
            result[speaker] = samples
        else:
            print(f"注意: {speaker} は短いsegmentの連結を試みても比較用sampleを作れませんでした。", file=sys.stderr)
    return result


def _chunk_id(speaker_id: str) -> str:
    return speaker_id.split("-", 1)[0]


def _average(vectors: list[Sequence[float]], error_class: type[Exception]) -> list[float]:
    if not vectors or not vectors[0]:
        raise error_class("speaker embeddingが空です。")
    size = len(vectors[0])
    if any(len(vector) != size for vector in vectors):
        raise error_class("speaker embeddingの次元が一致しません。")
    return [sum(vector[index] for vector in vectors) / len(vectors) for index in range(size)]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return 0.0 if not left_norm or not right_norm else sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def _manifest_audio_paths(manifest_path: Path, error_class: type[Exception]) -> dict[str, Path]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise error_class(f"manifestの解析に失敗しました: {manifest_path}: {exc}") from exc
    chunks = manifest.get("chunks", []) if isinstance(manifest, dict) else []
    return {str(chunk.get("id")): manifest_path.parent / str(chunk.get("audio_path", "")) for chunk in chunks if isinstance(chunk, dict)}


def _extract_embeddings(samples: dict[str, list[list[tuple[float, float]]]], audio_paths: dict[str, Path], provider: EmbeddingProvider, error_class: type[Exception]) -> dict[str, list[float]]:
    embeddings: dict[str, list[float]] = {}
    with tempfile.TemporaryDirectory() as temporary_dir:
        temp_dir = Path(temporary_dir)
        for speaker, speaker_samples in samples.items():
            audio_path = audio_paths.get(_chunk_id(speaker))
            if audio_path is None or not audio_path.is_file():
                print(f"注意: {speaker} のchunk音声が見つかりません。", file=sys.stderr)
                continue
            vectors: list[Sequence[float]] = []
            for index, ranges in enumerate(speaker_samples):
                wav_path = temp_dir / f"{speaker}-{index}.wav"
                extracted_paths: list[Path] = []
                sample_failed = False
                for range_index, (start, end) in enumerate(ranges):
                    extracted_path = wav_path if len(ranges) == 1 else temp_dir / f"{speaker}-{index}-{range_index}.wav"
                    command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(audio_path), "-ss", str(start), "-to", str(end), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(extracted_path)]
                    try:
                        result = subprocess.run(command, capture_output=True, text=True, check=False)
                    except OSError:
                        result = None
                    if result is None or result.returncode != 0:
                        sample_failed = True
                        print(f"注意: {speaker} のsample抽出に失敗しました。", file=sys.stderr)
                        break
                    extracted_paths.append(extracted_path)
                if sample_failed:
                    continue
                if len(extracted_paths) > 1:
                    concat_list = temp_dir / f"{speaker}-{index}.concat.txt"
                    concat_list.write_text(
                        "".join(f"file '{path}'\n" for path in extracted_paths), encoding="utf-8"
                    )
                    command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(wav_path)]
                    try:
                        result = subprocess.run(command, capture_output=True, text=True, check=False)
                    except OSError:
                        result = None
                    if result is None or result.returncode != 0:
                        print(f"注意: {speaker} のsample連結に失敗しました。", file=sys.stderr)
                        continue
                try:
                    vectors.append(provider.embed(wav_path))
                except Exception as exc:
                    if isinstance(exc, error_class):
                        raise
                    print(f"注意: {speaker} のsample埋め込み計算に失敗しました: {exc}", file=sys.stderr)
            if vectors:
                embeddings[speaker] = _average(vectors, error_class)
            else:
                print(f"注意: {speaker} に利用可能なsampleがありません。", file=sys.stderr)
    return embeddings


def _atomic_write(path: Path, rows: list[MappingLine], error_class: type[Exception]) -> None:
    lines: list[str] = []
    for index, row in enumerate(rows):
        if row.kind == "tool_comment":
            if row.raw.strip().startswith("# speaker-auto:"):
                for following in rows[index + 1 :]:
                    if following.kind == "mapping":
                        if following.classification == "auto_assigned":
                            lines.append(row.raw)
                        break
                    if following.kind not in ("tool_comment", "user_comment", "chunk_range_header"):
                        break
            continue
        if row.kind == "mapping":
            if row.classification != "auto_assigned" and row.generated_comments:
                lines.extend(row.generated_comments)
        if row.kind == "mapping":
            lines.append(f"{row.speaker_id}={row.name}")
        else:
            lines.append(row.raw)
    temporary_path = path.with_name(path.name + ".tmp")
    try:
        temporary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(temporary_path, path)
    except OSError as exc:
        raise error_class(f"speaker mapの保存に失敗しました: {path}: {exc}") from exc


def annotate_speaker_matches(merged_path: Path, speakers_path: Path, manifest_path: Path, auto_threshold: float, suggest_threshold: float, auto_margin: float = SPEAKER_AUTO_MARGIN, provider: EmbeddingProvider | None = None, error_class: type[Exception] = RuntimeError, require_ffmpeg_fn: Any = None) -> None:
    """Regenerate matching provenance while preserving all user-owned map content."""
    rows = parse_speakers_file(speakers_path, error_class)
    mappings = [row for row in rows if row.kind == "mapping" and row.speaker_id]
    if not mappings:
        _atomic_write(speakers_path, rows, error_class)
        return
    try:
        payload = json.loads(merged_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise error_class(f"merged JSONの解析に失敗しました: {merged_path}: {exc}") from exc
    if require_ffmpeg_fn is not None:
        require_ffmpeg_fn()
    elif shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise error_class("speaker matchingに必要なffmpeg / ffprobeをインストールしてください。")
    provider = provider or SpeechBrainEmbeddingProvider(error_class)
    samples = _samples(payload, {row.speaker_id for row in mappings})
    embeddings = _extract_embeddings(samples, _manifest_audio_paths(manifest_path, error_class), provider, error_class)
    for row in mappings:
        if row.classification == "human_confirmed" and row.speaker_id not in embeddings:
            print(f"注意: reference {row.speaker_id}={row.name} はembedding化できず比較に使われません。", file=sys.stderr)
    references = [row for row in mappings if row.classification == "human_confirmed" and row.speaker_id in embeddings]
    candidates = [
        row for row in mappings
        if row.classification == "empty" and row.speaker_id in embeddings
    ]
    for candidate in candidates:
        scores: dict[str, list[tuple[float, str]]] = {}
        for reference in references:
            if _chunk_id(candidate.speaker_id) == _chunk_id(reference.speaker_id):
                continue
            similarity = cosine_similarity(embeddings[candidate.speaker_id], embeddings[reference.speaker_id])
            scores.setdefault(reference.name, []).append((similarity, reference.speaker_id))
        ranked = sorted(
            (
                (sum(similarity for similarity, _ in sorted(items, reverse=True)[:SPEAKER_SCORE_TOP_N]) / min(len(items), SPEAKER_SCORE_TOP_N), name, max(items)[1])
                for name, items in scores.items()
            ),
            reverse=True,
        )
        auto_assigned = False
        if ranked:
            best_similarity, best_name, best_reference = ranked[0]
            second_similarity = ranked[1][0] if len(ranked) > 1 else -1.0
            if best_similarity >= auto_threshold and best_similarity - second_similarity + 1e-12 >= auto_margin:
                candidate.name = best_name
                candidate.generated_comments = [f"# speaker-auto: name={best_name} reference={best_reference} similarity={best_similarity:.2f}"]
                auto_assigned = True
            elif best_similarity >= suggest_threshold:
                candidate.generated_comments = [f"# speaker-match: name={best_name} reference={best_reference} similarity={best_similarity:.2f}"]
        if not auto_assigned:
            peer_id, peer_similarity = "", -1.0
            for peer in candidates:
                if peer is candidate or peer.name or _chunk_id(candidate.speaker_id) == _chunk_id(peer.speaker_id):
                    continue
                similarity = cosine_similarity(embeddings[candidate.speaker_id], embeddings[peer.speaker_id])
                if similarity > peer_similarity:
                    peer_id, peer_similarity = peer.speaker_id, similarity
            if peer_id and peer_similarity >= suggest_threshold:
                if candidate.generated_comments is None:
                    candidate.generated_comments = []
                candidate.generated_comments.append(f"# speaker-match: candidate={peer_id} similarity={peer_similarity:.2f}")
    _atomic_write(speakers_path, rows, error_class)
