"""Offline research evaluator for speaker-matching calibration.

This is deliberately separate from the normal transcription CLI.  It reads a
merged transcript and a human-reviewed speaker map, then reuses the production
sampling and embedding extraction functions so calibration does not drift from
runtime behavior.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

from speaker_matching import (
    SPEAKER_AUTO_MARGIN,
    SPEAKER_SCORE_TOP_N,
    SpeechBrainEmbeddingProvider,
    _extract_embeddings,
    _manifest_audio_paths,
    _samples,
    cosine_similarity,
    parse_speakers_file,
)


class EvaluationError(Exception):
    pass


def _percentile(values: Sequence[float], percent: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _distribution(values: Sequence[float]) -> dict[str, float | int]:
    return {
        "n": len(values), "mean": sum(values) / len(values) if values else 0.0,
        "min": min(values) if values else 0.0,
        "max": max(values) if values else 0.0,
        "p10": _percentile(values, 10),
        "p50": _percentile(values, 50),
        "p90": _percentile(values, 90),
    }


def _load_cache(path: Path) -> dict[str, list[float]]:
    try:
        if path.suffix == ".npz":
            import numpy as np

            with np.load(path) as data:
                return {key: [float(item) for item in data[key].tolist()] for key in data.files}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(key): [float(item) for item in value] for key, value in data.items()}
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise EvaluationError(f"embedding cacheを読み込めません: {path}: {exc}") from exc


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_cache(path: Path, embeddings: dict[str, list[float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".npz":
        try:
            import numpy as np
        except ImportError as exc:
            raise EvaluationError(".npz cacheにはnumpyが必要です。JSONのcache pathを指定してください。") from exc
        np.savez(path, **embeddings)
        return
    _write_json(path, embeddings)


def _chunk_id(speaker_id: str) -> str:
    return speaker_id.split("-", 1)[0]


def _pairs(names: dict[str, str], embeddings: dict[str, list[float]], excluded: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    same, different = [], []
    ids = [speaker_id for speaker_id in sorted(embeddings) if speaker_id not in excluded and speaker_id in names]
    for index, left in enumerate(ids):
        for right in ids[index + 1 :]:
            if _chunk_id(left) == _chunk_id(right):
                continue
            item = {"left": left, "right": right, "similarity": cosine_similarity(embeddings[left], embeddings[right])}
            (same if names[left] == names[right] else different).append(item)
    return same, different


def _threshold_rows(same: list[dict[str, Any]], different: list[dict[str, Any]], thresholds: list[float]) -> list[dict[str, Any]]:
    rows = []
    for threshold in thresholds:
        tp = sum(item["similarity"] >= threshold for item in same)
        fp = sum(item["similarity"] >= threshold for item in different)
        fn, tn = len(same) - tp, len(different) - fp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        rows.append({
            "threshold": threshold, "TP": tp, "FN": fn, "FP": fp, "TN": tn,
            "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "false_accept_rate": fp / (fp + tn) if fp + tn else 0.0,
            "false_reject_rate": fn / (tp + fn) if tp + fn else 0.0,
            "false_positive_pairs": [item for item in different if item["similarity"] >= threshold],
            "false_negative_pairs": [item for item in same if item["similarity"] < threshold],
        })
    return rows


def _recommended_threshold(sweep: list[dict[str, Any]]) -> float:
    if not sweep:
        raise EvaluationError("threshold sweepが空です。")
    return max(sweep, key=lambda row: (row["f1"], -row["threshold"]))["threshold"]


def _score_decisions(names: dict[str, str], embeddings: dict[str, list[float]], excluded: set[str], top_n: int, auto: float, margin: float) -> dict[str, Any]:
    decisions = []
    candidates = [speaker_id for speaker_id in sorted(embeddings) if speaker_id in names and speaker_id not in excluded]
    for candidate in candidates:
        by_name: dict[str, list[float]] = {}
        for reference in candidates:
            if reference == candidate or _chunk_id(reference) == _chunk_id(candidate):
                continue
            by_name.setdefault(names[reference], []).append(cosine_similarity(embeddings[candidate], embeddings[reference]))
        ranked = sorted(((sum(sorted(scores, reverse=True)[:top_n]) / min(len(scores), top_n), name) for name, scores in by_name.items()), reverse=True)
        if not ranked:
            continue
        score, assigned = ranked[0]
        second = ranked[1][0] if len(ranked) > 1 else -1.0
        accepted = score >= auto and score - second >= margin
        decisions.append({"candidate": candidate, "assigned": assigned, "actual": names[candidate], "score": score, "margin": score - second, "auto": accepted, "correct": assigned == names[candidate]})
    accepted = [item for item in decisions if item["auto"]]
    tp = sum(item["correct"] for item in accepted)
    fp = len(accepted) - tp
    fn = sum(not item["auto"] for item in decisions if item["correct"])
    return {"decisions": decisions, "auto_assignments": len(accepted), "TP": tp, "FP": fp, "FN": fn, "precision": tp / len(accepted) if accepted else 0.0, "recall": tp / (tp + fn) if tp + fn else 0.0}


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    try:
        payload = json.loads(args.merged_json.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluationError(f"merged JSONを読み込めません: {args.merged_json}: {exc}") from exc
    rows = parse_speakers_file(args.ground_truth, EvaluationError)
    names = {row.speaker_id: row.name for row in rows if row.kind == "mapping" and row.name}
    samples = _samples(payload, set(names))
    if args.cache and args.cache.is_file():
        embeddings = _load_cache(args.cache)
    else:
        manifest = args.manifest or args.merged_json.with_name(args.merged_json.name.removesuffix(".merged.json") + ".manifest.json")
        provider = SpeechBrainEmbeddingProvider(EvaluationError)
        embeddings = _extract_embeddings(samples, _manifest_audio_paths(manifest, EvaluationError), provider, EvaluationError)
        if args.cache:
            _write_cache(args.cache, embeddings)
    excluded = set(args.exclude)
    same, different = _pairs(names, embeddings, excluded)
    thresholds = [float(item) for item in args.thresholds.split(",")]
    sweep = _threshold_rows(same, different, thresholds)
    recommended = _recommended_threshold(sweep)
    old = _score_decisions(names, embeddings, excluded, 1, 0.85, 0.0)
    new = _score_decisions(names, embeddings, excluded, SPEAKER_SCORE_TOP_N, 0.75, SPEAKER_AUTO_MARGIN)
    newly_packed = sum(
        speaker_id in embeddings
        and any(len(sample) > 1 for sample in speaker_samples)
        and not any(len(sample) == 1 for sample in speaker_samples)
        for speaker_id, speaker_samples in samples.items()
    )
    packed_speaker_count = sum(any(len(sample) > 1 for sample in speaker_samples) for speaker_samples in samples.values())
    multi_range_sample_count = sum(len(sample) > 1 for speaker_samples in samples.values() for sample in speaker_samples)
    result = {
        "coverage": {
            "embedded": len(embeddings), "total": len(names), "unavailable": sorted(set(names) - set(embeddings)),
            "newly_comparable_from_short_segment_packing": newly_packed,
            "chunk_speakers_with_packed_samples": packed_speaker_count,
            "multi_range_samples": multi_range_sample_count,
        },
        "excluded": sorted(excluded),
        "same_speaker": _distribution([item["similarity"] for item in same]),
        "different_speaker": _distribution([item["similarity"] for item in different]),
        "threshold_sweep": sweep,
        "old_max_no_margin": old,
        "new_top_n_margin": new,
        "recommended_threshold": recommended,
    }
    return result


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["threshold", "TP", "FN", "FP", "TN", "precision", "recall", "f1", "false_accept_rate", "false_reject_rate"]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: row[field] for field in fields} for row in rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline speaker-matching calibration evaluator")
    parser.add_argument("merged_json", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--thresholds", default="0.60,0.65,0.70,0.75,0.80,0.84,0.85,0.88")
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        result = evaluate(args)
    except EvaluationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _write_json(args.json, result)
    if args.csv:
        _write_csv(args.csv, result["threshold_sweep"])
    coverage = result["coverage"]
    print(f"coverage: {coverage['embedded']}/{coverage['total']} unavailable={','.join(coverage['unavailable'])}")
    for label in ("old_max_no_margin", "new_top_n_margin"):
        summary = result[label]
        print(f"{label}: auto={summary['auto_assignments']} FP={summary['FP']} FN={summary['FN']} precision={summary['precision']:.3f} recall={summary['recall']:.3f}")
    print(f"pair-level F1 recommended threshold: {result['recommended_threshold']:.2f}")
    print("The shipped 0.75 auto threshold is deliberately more conservative: auto assignment also uses top-N scoring and a margin gate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
