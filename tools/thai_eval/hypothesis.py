"""Read local ASR raw JSON files without contacting any service."""

import glob, hashlib, json, os


class HypothesisError(Exception):
    pass


def load_hypothesis(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise HypothesisError("hypothesis file is missing: %s" % path)
    except UnicodeDecodeError:
        raise HypothesisError("hypothesis file is not UTF-8: %s" % path)
    except (OSError, json.JSONDecodeError) as error:
        raise HypothesisError("cannot read hypothesis JSON: %s" % error)
    if not isinstance(data, dict):
        raise HypothesisError("hypothesis JSON must be an object")
    if "text" not in data and "segments" not in data:
        raise HypothesisError("hypothesis has neither text nor segments")
    segments = data.get("segments") or []
    if not isinstance(segments, list):
        raise HypothesisError("hypothesis segments must be a list")
    text = data.get("text")
    if text is None:
        text = " ".join(
            str(item.get("text", "")) for item in segments if isinstance(item, dict)
        )
    if not isinstance(text, str):
        raise HypothesisError("hypothesis text must be a string")
    normalized_segments = [
        {
            "start": item.get("start"),
            "end": item.get("end"),
            "speaker": item.get("speaker"),
            "text": item.get("text", ""),
        }
        for item in segments
        if isinstance(item, dict)
    ]
    with open(path, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    return {
        "path": str(path),
        "sha256": digest,
        "text": text,
        "segments": normalized_segments,
        "schema": "segmented" if "segments" in data else "flat_text",
        "duration": data.get("duration") if "segments" in data else None,
    }


def discover_runs(runs_dir):
    found = []
    for name in sorted(os.listdir(runs_dir)):
        directory = os.path.join(runs_dir, name)
        if not os.path.isdir(directory):
            continue
        raw = sorted(glob.glob(os.path.join(directory, "*.raw.json")))
        if not raw:
            continue
        meta = sorted(glob.glob(os.path.join(directory, "*.meta.json")))
        audio_name = None
        if meta:
            try:
                with open(meta[0], encoding="utf-8") as handle:
                    audio_name = json.load(handle).get("input", {}).get("name")
            except (OSError, ValueError, AttributeError):
                pass
        found.append(
            {
                "model": name,
                "raw_json": raw[0],
                "meta_json": meta[0] if meta else None,
                "audio_name": audio_name,
            }
        )
    return found
