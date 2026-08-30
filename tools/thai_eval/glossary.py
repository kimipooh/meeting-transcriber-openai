"""Local proper-term reporting; it never declares an ASR result correct."""

import json

from .cer import levenshtein
from .normalize import normalize_text


def load_glossary(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or not isinstance(data.get("terms"), list)
    ):
        raise ValueError("invalid glossary schema")
    return data


def find_terms(reference_text, hypothesis_text, glossary, raw_reference_text=None):
    """Match terms against normalized reference_text; raw_reference_text is display-only."""
    reference = normalize_text(reference_text)
    hypothesis = normalize_text(hypothesis_text)
    display_reference = (
        raw_reference_text if raw_reference_text is not None else reference_text
    )
    reports = []
    for term in glossary["terms"]:
        key = normalize_text(term.get("source_text", ""))
        occurrences = reference.count(key)
        if not key or not occurrences:
            continue
        best_distance = None
        best_candidate = None
        for size in range(max(1, len(key) - 3), len(key) + 4):
            for start in range(max(0, len(hypothesis) - size + 1)):
                candidate = hypothesis[start : start + size]
                if (
                    best_distance is not None
                    and abs(len(candidate) - len(key)) > best_distance
                ):
                    continue
                distance = levenshtein(key, candidate)["distance"]
                if best_distance is None or (distance, candidate) < (
                    best_distance,
                    best_candidate,
                ):
                    best_distance, best_candidate = distance, candidate
        if best_distance is None:
            best_distance = len(key)
        candidate = best_candidate if best_distance <= 0.6 * len(key) else None
        raw_term = term.get("source_text", "")
        raw_position = display_reference.find(raw_term)
        if raw_position < 0:
            raw_position = 0
        context = display_reference[
            max(0, raw_position - 25) : raw_position + len(raw_term) + 25
        ]
        reports.append(
            {
                "id": term.get("id"),
                "source_text": raw_term,
                "category": term.get("category"),
                "reference_occurrences": occurrences,
                "reference_context": context,
                "hypothesis_candidate": candidate,
                "edit_distance": best_distance if candidate is not None else None,
                "normalized_edit_distance": (
                    round(float(best_distance) / len(key), 3)
                    if candidate is not None
                    else None
                ),
                "exact_match": best_distance == 0 if candidate is not None else False,
            }
        )
    return reports
