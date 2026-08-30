"""Reference-span estimation using Thai character n-gram Dice similarity."""

from collections import Counter
from difflib import SequenceMatcher

from .normalize import normalize_text


def char_ngrams(text, n=3):
    return Counter(text[i : i + n] for i in range(max(0, len(text) - n + 1)))


def dice_similarity(a_counter, b_counter):
    total = sum(a_counter.values()) + sum(b_counter.values())
    if not total:
        return 0.0
    return 2.0 * sum((a_counter & b_counter).values()) / total


def thai_only(text):
    return "".join(char for char in text if "\u0e00" <= char <= "\u0e7f")


def cross_check_time_markers(
    units, start_index, end_index, clip_offset_seconds, clip_duration_seconds
):
    markers = [
        marker
        for unit in units
        if start_index <= unit.get("index", -1) <= end_index
        for marker in unit.get("time_markers", [])
    ]
    if not markers:
        return {"agrees": False, "detail": "no time markers in selected span"}
    low = clip_offset_seconds - 60
    high = clip_offset_seconds + clip_duration_seconds + 60
    agrees = all(low <= marker["seconds"] <= high for marker in markers)
    return {
        "agrees": agrees,
        "detail": "markers %s clip window"
        % ("fall inside" if agrees else "fall outside"),
    }


def estimate_span(
    units,
    hypothesis_text,
    ngram=3,
    min_ratio=0.5,
    max_ratio=2.0,
    max_window_units=80,
    clip_offset_seconds=None,
    clip_duration_seconds=None,
):
    usable = [unit for unit in units if unit.get("kind") == "utterance"]
    hypothesis_key = thai_only(normalize_text(hypothesis_text, "evaluation"))
    grams = char_ngrams(hypothesis_key, ngram)
    scored = []
    for start in range(len(usable)):
        window = ""
        for end in range(start, min(len(usable), start + max_window_units)):
            window += thai_only(
                normalize_text(usable[end].get("source_text", ""), "evaluation")
            )
            if len(window) > max_ratio * len(hypothesis_key):
                break
            if len(window) >= min_ratio * len(hypothesis_key):
                scored.append(
                    (
                        dice_similarity(char_ngrams(window, ngram), grams),
                        start,
                        end,
                        window,
                    )
                )
    if not scored:
        return {
            "method": "char-ngram-dice",
            "ngram": ngram,
            "start_index": None,
            "end_index": None,
            "score": 0.0,
            "reference_chars": 0,
            "hypothesis_chars": len(hypothesis_key),
            "confidence": "low",
            "margin": 0.0,
            "confidence_basis": "score only",
            "matching_phrases": [],
            "time_marker_span": None,
            "time_cross_check": None,
            "candidates": [],
        }
    scored.sort(key=lambda row: (-row[0], row[1], row[2]))
    best = scored[0]
    alternatives = []
    for row in scored:
        if all(abs(row[1] - old[1]) >= 5 for old in alternatives):
            alternatives.append(row)
        if len(alternatives) == 5:
            break
    margin = best[0] - (alternatives[1][0] if len(alternatives) > 1 else 0.0)
    start_index = usable[best[1]]["index"]
    end_index = usable[best[2]]["index"]
    time_check = None
    if clip_offset_seconds is not None and clip_duration_seconds is not None:
        time_check = cross_check_time_markers(
            units, start_index, end_index, clip_offset_seconds, clip_duration_seconds
        )
    if best[0] >= 0.45 and time_check and time_check["agrees"]:
        confidence, basis = "high", "score+time-markers"
    elif best[0] >= 0.45 and margin >= 0.02:
        confidence, basis = "high", "score+margin"
    elif best[0] >= 0.30:
        confidence, basis = "medium", "score only"
    else:
        confidence, basis = "low", "score only"
    blocks = SequenceMatcher(None, best[3], hypothesis_key).get_matching_blocks()
    phrases = [
        {
            "reference": best[3][max(0, block.a - 12) : block.a + block.size + 12],
            "hypothesis": hypothesis_key[
                max(0, block.b - 12) : block.b + block.size + 12
            ],
            "chars": block.size,
        }
        for block in sorted(blocks, key=lambda block: -block.size)
        if block.size >= 8
    ][:5]
    markers = [
        marker
        for unit in units
        if start_index <= unit.get("index", -1) <= end_index
        for marker in unit.get("time_markers", [])
    ]
    marker_span = None
    if markers:
        marker_span = {
            "section": markers[0].get("section"),
            "first_seconds": min(marker["seconds"] for marker in markers),
            "last_seconds": max(marker["seconds"] for marker in markers),
        }
    return {
        "method": "char-ngram-dice",
        "ngram": ngram,
        "start_index": start_index,
        "end_index": end_index,
        "score": best[0],
        "reference_chars": len(best[3]),
        "hypothesis_chars": len(hypothesis_key),
        "confidence": confidence,
        "margin": margin,
        "confidence_basis": basis,
        "matching_phrases": phrases,
        "time_marker_span": marker_span,
        "time_cross_check": time_check,
        "candidates": [
            {
                "start_index": usable[row[1]]["index"],
                "end_index": usable[row[2]]["index"],
                "score": row[0],
            }
            for row in alternatives
        ],
    }
