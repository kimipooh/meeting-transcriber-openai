"""Minimal DOCX reference extraction using only the standard library."""

import hashlib
import os
import re
import zipfile
from xml.etree import ElementTree

DEFAULT_SPEAKER_ROLES = {"question": "interviewer", "q": "interviewer"}
_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TIME = re.compile(r"นาที(?:ที่)?\s*(\d+)\s*[.:]\s*(\d+)")
_LABEL = re.compile(r"^\s*([^:：]{1,24}?)\s*[:：]+\s*")
_PAREN = re.compile(r"\(([^)]*)\)|（([^）]*)）")


def extract_paragraphs(docx_path):
    with zipfile.ZipFile(docx_path) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in root.iter(_NS + "p"):
        pieces = []
        for node in paragraph.iter():
            if node.tag == _NS + "t":
                pieces.append(node.text or "")
            elif node.tag == _NS + "tab":
                pieces.append(" ")
        paragraphs.append("".join(pieces))
    return paragraphs


def _markers(text, section):
    return [
        {
            "raw": match.group(0),
            "minute": int(match.group(1)),
            "second": int(match.group(2)),
            "seconds": int(match.group(1)) * 60 + int(match.group(2)),
            "section": section,
        }
        for match in _TIME.finditer(text)
    ]


def extract_reference(docx_path, speaker_roles=None):
    roles = dict(DEFAULT_SPEAKER_ROLES)
    roles.update({str(k).strip().lower(): v for k, v in (speaker_roles or {}).items()})
    units, sections, kept, warnings = [], [], [], []
    section = None
    for index, raw in enumerate(p for p in extract_paragraphs(docx_path) if p != ""):
        heading = re.match(r"^\s*Interview\s+(\d+)\s*$", raw, re.I)
        if heading:
            section = "Interview " + heading.group(1)
            if section not in sections:
                sections.append(section)
            kind, label, remainder = "section_heading", None, raw
        else:
            match = _LABEL.match(raw)
            label = match.group(1) if match else None
            remainder = raw[match.end() :] if match else raw
            while remainder.lstrip().startswith((":", "：")):
                remainder = remainder.lstrip()[1:].lstrip()
            compact = re.sub(r"[\s-]", "", raw)
            bare = _TIME.sub("", remainder)
            bare = re.sub(r"//.*?//", "", bare).strip()
            if compact == "จบคลิป":
                kind = "clip_end"
            elif not label and ("พูดเกี่ยวกับรูปภาพ" in raw or "ข้ามมา" in raw):
                kind = "photo_note"
            elif not label and len(bare) < 4:
                kind = "stage_note"
            else:
                kind = "utterance"
        annotations = []
        markers = _markers(remainder, section)

        def gesture(match):
            annotations.append({"type": "gesture", "raw": match.group(0)})
            return ""

        source = re.sub(r"//.*?//", gesture, remainder)

        def parenthetical(match):
            inside = match.group(1) if match.group(1) is not None else match.group(2)
            full = match.group(0)
            if _TIME.search(inside):
                typ = "time"
            elif any(word in inside for word in ("หัวเราะ", "ไม่ชัด", "เสียง", "รูป", "ชี้")):
                typ = "nonverbal"
            elif re.fullmatch(r"[\x00-\x7f\d\s]*", inside):
                typ = "note"
            else:
                kept.append({"unit_index": index, "text": full})
                return full
            annotations.append({"type": typ, "raw": full})
            return ""

        source = _PAREN.sub(parenthetical, source)
        for marker in markers:
            annotations.append({"type": "time", "raw": marker["raw"]})
        source = _TIME.sub("", source).strip()
        units.append(
            {
                "index": index,
                "section": section,
                "kind": kind,
                "speaker_label": label,
                "speaker_role": (
                    roles.get(label.strip().lower(), "unknown") if label else "unknown"
                ),
                "raw_text": raw,
                "source_text": source,
                "translation_en": None,
                "translation_ja": None,
                "time_markers": markers,
                "annotations": annotations,
            }
        )
    with open(docx_path, "rb") as handle:
        source_sha256 = hashlib.sha256(handle.read()).hexdigest()
    return {
        "schema_version": 1,
        "source": os.path.basename(str(docx_path)),
        "source_sha256": source_sha256,
        "sections": sections,
        "units": units,
        "kept_parentheticals": kept,
        "warnings": warnings,
    }
