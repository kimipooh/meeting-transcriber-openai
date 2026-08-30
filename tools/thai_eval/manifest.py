"""Reproducible, non-secret evaluation manifest helpers."""

import hashlib, json, os
from datetime import datetime
from . import __version__
from .normalize import normalization_report


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def build_manifest(
    audio=None, reference=None, results=None, mode="evaluation", executed_at=None
):
    return {
        "schema_version": 1,
        "tool": "tools/thai_eval",
        "tool_version": __version__,
        "normalization": normalization_report(mode),
        "executed_at": executed_at
        or datetime.now().astimezone().isoformat(timespec="seconds"),
        "audio": audio or {},
        "reference": reference or {},
        "results": results or [],
    }
