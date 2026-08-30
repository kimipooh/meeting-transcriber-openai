"""Command line interface for entirely local Thai ASR evaluation."""

import argparse
import json
import os
import sys

from .align import estimate_span
from .audio_locate import AudioLocateUnavailable, decoded_duration_seconds, locate_clip
from .cer import format_alignment, levenshtein
from .docx_extract import extract_reference
from .glossary import find_terms, load_glossary
from .hypothesis import discover_runs, load_hypothesis
from .manifest import build_manifest, sha256_file, sha256_text, write_json
from .normalize import normalization_report, normalize_text


def _span(value):
    try:
        start, end = value.split(":")
        return int(start), int(end)
    except ValueError:
        raise argparse.ArgumentTypeError("span must be A:B")


def _load_reference(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _text(reference, span, mode):
    units = [
        unit
        for unit in reference["units"]
        if unit["kind"] == "utterance"
        and (span is None or span[0] <= unit["index"] <= span[1])
    ]
    separator = "" if mode == "evaluation" else " "
    return separator.join(normalize_text(unit["source_text"], mode) for unit in units)


def _ensure(paths, force=False):
    existing = [path for path in paths if os.path.exists(path)]
    if existing and not force:
        raise ValueError(
            "refusing to overwrite existing output: %s (use --force)" % existing[0]
        )


def _evaluate(
    reference, span, hyp_path, model, out_dir, mode, no_alignment=False, force=False
):
    hypothesis = load_hypothesis(hyp_path)
    reference_text = _text(reference, span, mode)
    hypothesis_text = normalize_text(hypothesis["text"], mode)
    result = levenshtein(reference_text, hypothesis_text, not no_alignment)
    result.update(
        {"model": model, "mode": mode, "hypothesis_sha256": hypothesis["sha256"]}
    )
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, model + ".cer.json")
    alignment_path = os.path.join(out_dir, model + ".alignment.txt")
    _ensure([json_path, alignment_path], force)
    write_json(json_path, result)
    with open(alignment_path, "w", encoding="utf-8") as handle:
        handle.write(format_alignment(result["alignment"] or []))
    print(
        "model=%s cer=%s S=%s D=%s I=%s refchars=%s"
        % (
            model,
            "None" if result["cer"] is None else "%.4f" % result["cer"],
            result["substitutions"],
            result["deletions"],
            result["insertions"],
            result["reference_chars"],
        )
    )
    return result


def _extract(args):
    roles = None
    if args.speaker_roles:
        with open(args.speaker_roles, encoding="utf-8") as handle:
            roles = json.load(handle)
    reference = extract_reference(args.docx, roles)
    os.makedirs(args.out_dir, exist_ok=True)
    paths = [
        os.path.join(args.out_dir, name)
        for name in (
            "reference.units.json",
            "reference.raw.txt",
            "reference.strict.txt",
            "reference.normalized.txt",
        )
    ]
    _ensure(paths, args.force)
    write_json(paths[0], reference)
    with open(paths[1], "w", encoding="utf-8") as handle:
        handle.write("\n".join(unit["raw_text"] for unit in reference["units"]) + "\n")
    utterances = [
        unit["source_text"]
        for unit in reference["units"]
        if unit["kind"] == "utterance"
    ]
    for path, mode in zip(paths[2:], ("strict", "evaluation")):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                "\n".join(normalize_text(text, mode) for text in utterances) + "\n"
            )


def _audio_provenance(args):
    if not args.audio:
        return {}
    audio = {
        "name": os.path.basename(args.audio),
        "sha256": sha256_file(args.audio),
        "duration_seconds": None,
        "duration_source": "unknown",
    }
    try:
        audio["duration_seconds"] = decoded_duration_seconds(args.audio)
        audio["duration_source"] = "decoded"
    except AudioLocateUnavailable:
        pass
    if args.parent_audio:
        parent = {
            "name": os.path.basename(args.parent_audio),
            "sha256": sha256_file(args.parent_audio),
            "offset_seconds": None,
            "method": None,
            "score": None,
        }
        if args.clip_location_json:
            with open(args.clip_location_json, encoding="utf-8") as handle:
                location = json.load(handle)
            for key in ("offset_seconds", "method", "score"):
                parent[key] = location.get(key)
        elif args.clip_offset_seconds is not None:
            parent["offset_seconds"] = args.clip_offset_seconds
            parent["method"] = "caller-supplied"
        audio["parent"] = parent
    return audio


def _span_provenance(args):
    if args.span_json:
        with open(args.span_json, encoding="utf-8") as handle:
            span_data = json.load(handle)
        json_span = (span_data.get("start_index"), span_data.get("end_index"))
        if args.span is not None and args.span != json_span:
            raise ValueError("--span and --span-json disagree")
        span = json_span
        return span, {
            "span": {"start_index": span[0], "end_index": span[1]},
            "span_method": span_data.get("method"),
            "span_confidence": span_data.get("confidence"),
            "span_score": span_data.get("score"),
            "span_margin": span_data.get("margin"),
        }
    return args.span, {
        "span": (
            {"start_index": args.span[0], "end_index": args.span[1]}
            if args.span
            else None
        ),
        "span_method": "caller-supplied",
        "span_confidence": "unknown",
    }


def _write_summary(path, manifest, results, glossary):
    reference = manifest["reference"]
    audio = manifest["audio"]
    lines = [
        "# Thai ASR evaluation",
        "",
        "Run: %s" % manifest["executed_at"],
        "",
        "## Audio provenance",
        "",
        "- Audio: %s" % audio.get("name", "not supplied"),
        "- SHA-256: %s" % audio.get("sha256", "not available"),
        "- Duration: %s (%s)"
        % (audio.get("duration_seconds"), audio.get("duration_source", "unknown")),
        "",
        "## Reference and span",
        "",
        "- Reference: %s (%s)"
        % (reference.get("source"), reference.get("source_sha256")),
        "- Span: %s..%s"
        % (reference["span"]["start_index"], reference["span"]["end_index"]),
        "- Span method: %s; confidence: %s"
        % (reference.get("span_method"), reference.get("span_confidence")),
        "",
        "## Normalization",
        "",
        "- Mode: %s" % manifest["normalization"]["mode"],
        "- Rules: %s" % "; ".join(manifest["normalization"]["steps"]),
        "",
        "## Results",
        "",
        "| Model | CER | S | D | I |",
        "|---|---:|---:|---:|---:|",
    ]
    lines.extend(
        "| %s | %.4f | %s | %s | %s |"
        % (
            row["model"],
            row["cer"],
            row["substitutions"],
            row["deletions"],
            row["insertions"],
        )
        for row in results
    )
    lines.extend(["", "## Proper-noun report", ""])
    for model in glossary.get("models", []):
        lines.append("### %s" % model["model"])
        lines.append("")
        lines.append("| Term | Candidate | Distance |")
        lines.append("|---|---|---:|")
        lines.extend(
            "| %s | %s | %s |"
            % (term["source_text"], term["hypothesis_candidate"], term["edit_distance"])
            for term in model["terms"]
        )
        lines.append("")
    lines.extend(
        [
            "## Known limitations",
            "",
            "- CER does not determine linguistic correctness.",
            "- `gpt-4o-transcribe-diarize` may exceed CER 1.0 when largely English or romanized output is scored against Thai reference text; insertions can dominate (for example, 1511 insertions in the reviewed run).",
        ]
    )
    with open(path, "w", encoding="utf-8-sig") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("extract-reference")
    p.add_argument("--docx", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--speaker-roles")
    p.add_argument("--mode", default="evaluation", choices=("strict", "evaluation"))
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("align-reference")
    p.add_argument("--reference-json", required=True)
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--clip-offset-seconds", type=float)
    p.add_argument("--clip-duration-seconds", type=float)
    p.add_argument("--out", required=True)
    p = sub.add_parser("locate-clip")
    p.add_argument("--clip", required=True)
    p.add_argument("--parent", required=True)
    p.add_argument("--out")
    p = sub.add_parser("evaluate")
    p.add_argument("--reference-json", required=True)
    p.add_argument("--span", type=_span)
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--mode", default="evaluation", choices=("strict", "evaluation"))
    p.add_argument("--no-alignment", action="store_true")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("glossary-report")
    p.add_argument("--reference-json", required=True)
    p.add_argument("--span", type=_span)
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--glossary", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("evaluate-baseline")
    p.add_argument("--reference-json", required=True)
    p.add_argument("--span", type=_span)
    p.add_argument("--span-json")
    p.add_argument("--runs-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--audio")
    p.add_argument("--parent-audio")
    p.add_argument("--clip-offset-seconds", type=float)
    p.add_argument("--clip-location-json")
    p.add_argument("--glossary")
    p.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "extract-reference":
            _extract(args)
        elif args.command == "align-reference":
            reference = _load_reference(args.reference_json)
            result = estimate_span(
                reference["units"],
                load_hypothesis(args.hypothesis)["text"],
                clip_offset_seconds=args.clip_offset_seconds,
                clip_duration_seconds=args.clip_duration_seconds,
            )
            write_json(args.out, result)
        elif args.command == "locate-clip":
            result = locate_clip(args.clip, args.parent)
            if args.out:
                write_json(args.out, result)
            else:
                print(json.dumps(result, ensure_ascii=False))
        elif args.command == "evaluate":
            _evaluate(
                _load_reference(args.reference_json),
                args.span,
                args.hypothesis,
                args.model,
                args.out_dir,
                args.mode,
                args.no_alignment,
                args.force,
            )
        elif args.command == "glossary-report":
            reference = _load_reference(args.reference_json)
            report = find_terms(
                _text(reference, args.span, "evaluation"),
                load_hypothesis(args.hypothesis)["text"],
                load_glossary(args.glossary),
                _text(reference, args.span, "strict"),
            )
            write_json(args.out, report)
        else:
            reference = _load_reference(args.reference_json)
            span, span_info = _span_provenance(args)
            os.makedirs(args.out_dir, exist_ok=True)
            shared = [
                os.path.join(args.out_dir, "evaluation.manifest.json"),
                os.path.join(args.out_dir, "summary.md"),
            ]
            if args.glossary:
                shared.append(os.path.join(args.out_dir, "glossary-report.json"))
            _ensure(shared, args.force)
            runs = discover_runs(args.runs_dir)
            results = [
                _evaluate(
                    reference,
                    span,
                    run["raw_json"],
                    run["model"],
                    args.out_dir,
                    "evaluation",
                    force=args.force,
                )
                for run in runs
            ]
            ref_text = _text(reference, span, "evaluation")
            ref_info = {
                "source": reference.get("source"),
                "source_sha256": reference.get("source_sha256"),
                "normalized_sha256": sha256_text(ref_text),
                "reference_chars": len(ref_text),
            }
            ref_info.update(span_info)
            compact = [
                {
                    key: row.get(key)
                    for key in (
                        "model",
                        "hypothesis_sha256",
                        "reference_chars",
                        "hypothesis_chars",
                        "substitutions",
                        "deletions",
                        "insertions",
                        "cer",
                    )
                }
                for row in results
            ]
            manifest = build_manifest(
                audio=_audio_provenance(args), reference=ref_info, results=compact
            )
            write_json(os.path.join(args.out_dir, "evaluation.manifest.json"), manifest)
            report = {
                "schema_version": 1,
                "reference_span": ref_info["span"],
                "models": [],
            }
            if args.glossary:
                glossary = load_glossary(args.glossary)
                raw_reference = _text(reference, span, "strict")
                report["models"] = [
                    {
                        "model": run["model"],
                        "terms": find_terms(
                            ref_text,
                            load_hypothesis(run["raw_json"])["text"],
                            glossary,
                            raw_reference,
                        ),
                    }
                    for run in runs
                ]
                write_json(os.path.join(args.out_dir, "glossary-report.json"), report)
            _write_summary(
                os.path.join(args.out_dir, "summary.md"), manifest, results, report
            )
        return 0
    except Exception as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
