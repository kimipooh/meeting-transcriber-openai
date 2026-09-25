#!/usr/bin/env python3
"""Minimal Azure Foundry transcription connectivity test."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import requests
from dotenv import load_dotenv


API_VERSION = "2025-04-01-preview"
DEFAULT_MODEL = "gpt-4o-transcribe-diarize"
MODEL = DEFAULT_MODEL
MAX_CHUNK_SECONDS = 1800
MODEL_INFO: dict[str, dict[str, Any]] = {
    "gpt-4o-transcribe-diarize": {
        "deployment_env": "AZURE_FOUNDRY_DEPLOYMENT",
        "diarization": True,
        "response_format": "diarized_json",
        "send_chunking_strategy": True,
        "api_max_duration_seconds": 1500,
        "plan_max_chunk_seconds": 1200,
    },
    "gpt-transcribe": {
        "deployment_env": "AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT",
        "diarization": False,
        "response_format": "json",
        "send_chunking_strategy": False,
        "api_max_duration_seconds": None,
        "plan_max_chunk_seconds": MAX_CHUNK_SECONDS,
        # Prompt guidance is opt-in and is omitted unless explicitly supplied.
    },
}
MAX_FILE_SIZE = 25 * 1024 * 1024
TARGET_SIZE_BYTES = 20 * 1024 * 1024
MIN_CHUNK_SECONDS = 60
MAX_SPLIT_ATTEMPTS = 3
MANIFEST_SCHEMA_VERSION = 1
PROJECT_ROOT = Path(__file__).resolve().parent
VALIDATED_LANGUAGES: dict[str, frozenset[str]] = {
    "gpt-4o-transcribe-diarize": frozenset({"ja"}),
    "gpt-transcribe": frozenset(),
}
REQUIRED_ENV_VARS = (
    "AZURE_FOUNDRY_ENDPOINT",
    "AZURE_FOUNDRY_API_KEY",
)


class TranscriptionError(Exception):
    """Expected user-facing failure."""


def format_timestamp(seconds: int | float) -> str:
    """Convert seconds to a zero-padded HH:MM:SS timestamp."""
    try:
        total_seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        total_seconds = 0
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def output_paths(input_path: Path, output_dir: Path | None = None) -> tuple[Path, Path]:
    """Return raw JSON and Markdown output paths for an input file."""
    destination = output_dir if output_dir is not None else Path.cwd()
    return (
        destination / f"{input_path.stem}.raw.json",
        destination / f"{input_path.stem}.transcript.md",
    )


def raw_json_stem(input_path: Path) -> str:
    """Return the source stem, removing a conventional JSON suffix."""
    for suffix in (".raw.json", ".merged.json"):
        if input_path.name.endswith(suffix):
            return input_path.name[: -len(suffix)]
    return input_path.stem


def derived_output_path(
    input_path: Path, suffix: str, output_dir: Path | None
) -> Path:
    destination = output_dir if output_dir is not None else Path.cwd()
    return destination / f"{raw_json_stem(input_path)}{suffix}"


def load_config(model: str = DEFAULT_MODEL) -> dict[str, str]:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        raise TranscriptionError(
            ".env が見つかりません。.env.example をコピーして設定してください。"
        )

    load_dotenv(env_path)
    deployment_env = MODEL_INFO[model]["deployment_env"]
    required = REQUIRED_ENV_VARS + (deployment_env,)
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise TranscriptionError(
            ".env の必須項目が未設定です: " + ", ".join(missing)
        )

    config = {name: os.environ[name].strip() for name in REQUIRED_ENV_VARS}
    config["AZURE_FOUNDRY_DEPLOYMENT"] = os.environ[deployment_env].strip()
    parsed = urlparse(config["AZURE_FOUNDRY_ENDPOINT"])
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise TranscriptionError(
            "AZURE_FOUNDRY_ENDPOINT は https://<resource-host> 形式で設定してください。"
        )
    return config


def validate_input(input_path: Path, allow_oversize: bool = False) -> None:
    if not input_path.is_file():
        raise TranscriptionError(f"入力ファイルが見つかりません: {input_path}")
    size = input_path.stat().st_size
    if size > MAX_FILE_SIZE and not allow_oversize:
        raise TranscriptionError(
            f"入力ファイルが25MB上限を超えています ({size} bytes)。\n"
            "長時間音声を分割して処理するには --auto-split を指定してください。\n"
            "（分割にはffmpeg / ffprobeが必要です）"
        )


def build_url(endpoint: str, deployment: str) -> str:
    deployment_id = quote(deployment, safe="")
    return (
        f"{endpoint.rstrip('/')}/openai/deployments/{deployment_id}"
        f"/audio/transcriptions?api-version={API_VERSION}"
    )


def redact(text: str, secret: str, endpoint: str, deployment: str = "") -> str:
    safe_text = text.replace(secret, "***") if secret else text
    if deployment:
        safe_text = safe_text.replace(deployment, "***")
    return safe_text.replace(endpoint.rstrip("/"), "<AZURE_FOUNDRY_ENDPOINT>")


def azure_error_message(response: requests.Response) -> str:
    try:
        body = response.json()
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if isinstance(error, dict) and error.get("detail"):
                return str(error["detail"])
            if body.get("message"):
                return str(body["message"])
            if body.get("detail"):
                return str(body["detail"])
    except ValueError:
        pass
    return response.text.strip()[:2000] or "Azureからエラー詳細が返されませんでした。"


def raise_for_http_error(
    response: requests.Response, api_key: str, endpoint: str, deployment: str = ""
) -> None:
    if response.status_code < 400:
        return

    status = response.status_code
    detail = redact(azure_error_message(response), api_key, endpoint, deployment)
    if status in (401, 403):
        guidance = "認証ヘッダー api-key とAPIキーの権限を確認してください。"
    elif status == 404:
        guidance = (
            "Endpointのホスト形式、URLパス、デプロイ名、api-versionを確認してください。"
        )
    elif status == 429:
        guidance = "レート制限またはクォータを確認し、時間を置いて再試行してください。"
    elif status == 400 and "audio duration" in detail.lower() and (
        "longer than" in detail.lower() or "maximum" in detail.lower()
    ):
        guidance = (
            "モデルの音声時間上限を確認し、--auto-split による分割と"
            "ffprobeで実測したchunk長を確認してください。"
        )
    elif 400 <= status < 500:
        guidance = (
            "endpoint形式、api-version、deployment設定、model/form項目を確認してください。"
        )
    else:
        guidance = "Azure側のサービス状態を確認し、時間を置いて再試行してください。"
    raise TranscriptionError(f"HTTP {status}: {detail}\n確認事項: {guidance}")


def now_iso8601() -> str:
    """Return a timezone-aware ISO 8601 timestamp."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    """Calculate a file SHA-256 digest without loading it all into memory."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source_file:
            for block in iter(lambda: source_file.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise TranscriptionError(f"ファイルのSHA-256計算に失敗しました: {path}: {exc}") from exc
    return digest.hexdigest()


def require_ffmpeg() -> None:
    """Require both ffmpeg and ffprobe for the long-audio path."""
    missing = [name for name in ("ffmpeg", "ffprobe") if shutil.which(name) is None]
    if missing:
        raise TranscriptionError(
            "長時間音声の分割に必要なコマンドが見つかりません: "
            + ", ".join(missing)
            + "。ffmpeg / ffprobeをインストールしてください。"
        )


def probe_duration(path: Path) -> float:
    """Read media duration with ffprobe."""
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        duration = float(result.stdout.strip()) if result.returncode == 0 else 0.0
    except (OSError, ValueError) as exc:
        raise TranscriptionError(
            f"ffprobeでdurationを取得できません: {path}。"
            "手動で事前分割してください。"
        ) from exc
    if result.returncode != 0 or not math.isfinite(duration) or duration <= 0:
        detail = result.stderr.strip()[-2000:]
        suffix = f"\nffprobe: {detail}" if detail else ""
        raise TranscriptionError(
            f"ffprobeでdurationを取得できません: {path}。"
            f"手動で事前分割してください。{suffix}"
        )
    return duration


def plan_chunk_seconds(
    size_bytes: int, duration_seconds: float, target_size_bytes: int,
    model: str = DEFAULT_MODEL,
) -> int:
    """Plan a time-based chunk length from the effective bytes per second."""
    if duration_seconds <= 0:
        raise TranscriptionError("duration_secondsは0より大きい値が必要です。")
    bytes_per_second = size_bytes / duration_seconds
    if bytes_per_second <= 0:
        raise TranscriptionError("入力ファイルサイズが不正です。")
    planned = math.floor(target_size_bytes / bytes_per_second)
    return max(MIN_CHUNK_SECONDS, min(MODEL_INFO[model]["plan_max_chunk_seconds"], planned))


def _chunk_pattern(chunk_dir: Path, stem: str, ext: str) -> Path:
    return chunk_dir / f"{stem}.c%03d{ext}"


def _remove_existing_chunks(chunk_dir: Path, stem: str, ext: str) -> None:
    for path in chunk_dir.glob(f"{stem}.c[0-9][0-9][0-9]{ext}"):
        if path.is_file():
            path.unlink()


def _run_split_audio(
    source: Path, chunk_dir: Path, stem: str, ext: str, chunk_seconds: int
) -> tuple[list[Path], list[str]]:
    chunk_dir.mkdir(parents=True, exist_ok=True)
    _remove_existing_chunks(chunk_dir, stem, ext)
    pattern = _chunk_pattern(chunk_dir, stem, ext)
    base_command = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-f",
        "segment",
        "-segment_time",
        str(chunk_seconds),
    ]
    command = [
        *base_command,
        "-segment_start_number",
        "1",
        "-reset_timestamps",
        "1",
        "-c",
        "copy",
        str(pattern),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise TranscriptionError(f"ffmpegの実行に失敗しました: {exc}") from exc

    stderr_lower = result.stderr.lower()
    start_number_rejected = result.returncode != 0 and (
        "segment_start_number" in stderr_lower
        and ("not found" in stderr_lower or "unrecognized" in stderr_lower)
    )
    if start_number_rejected:
        _remove_existing_chunks(chunk_dir, stem, ext)
        command = [
            *base_command,
            "-reset_timestamps",
            "1",
            "-c",
            "copy",
            str(pattern),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            zero_based = sorted(
                chunk_dir.glob(f"{stem}.c[0-9][0-9][0-9]{ext}"), reverse=True
            )
            for old_path in zero_based:
                number_text = old_path.name[len(stem) + 2 : len(stem) + 5]
                new_number = int(number_text) + 1
                old_path.rename(chunk_dir / f"{stem}.c{new_number:03d}{ext}")

    if result.returncode != 0:
        detail = result.stderr.strip()[-2000:] or "ffmpegから詳細が返されませんでした。"
        raise TranscriptionError(
            f"ffmpegによる分割に失敗しました: {detail}\n"
            "-c copyが入力形式に対応していない可能性があります。"
            "音声を手動で事前変換または分割してください。"
        )

    chunks = sorted(chunk_dir.glob(f"{stem}.c[0-9][0-9][0-9]{ext}"))
    if not chunks:
        raise TranscriptionError(
            "ffmpegは成功しましたがchunkが生成されませんでした。"
            "手動で事前分割してください。"
        )
    return chunks, command


def split_audio(
    source: Path, chunk_dir: Path, stem: str, ext: str, chunk_seconds: int
) -> list[Path]:
    """Split audio with ffmpeg stream copy and return one-based chunk paths."""
    chunks, _ = _run_split_audio(source, chunk_dir, stem, ext, chunk_seconds)
    return chunks


def save_manifest(manifest_path: Path, manifest: dict[str, Any]) -> None:
    """Atomically save a UTF-8 JSON manifest without a BOM."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest["updated_at"] = now_iso8601()
    temporary_path = manifest_path.with_name(manifest_path.name + ".tmp")
    try:
        temporary_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, manifest_path)
    except OSError as exc:
        raise TranscriptionError(f"manifestの保存に失敗しました: {manifest_path}: {exc}") from exc


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load a manifest without deleting a corrupt file."""
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TranscriptionError(
            f"manifestの解析に失敗しました: {manifest_path}: {exc}。"
            "内容を確認し、必要に応じて手動で削除または退避してください。"
        ) from exc
    if not isinstance(manifest, dict):
        raise TranscriptionError(
            f"manifestの形式が不正です: {manifest_path}。"
            "内容を確認し、必要に応じて手動で削除または退避してください。"
        )
    return manifest


def acquire_lock(lock_path: Path) -> None:
    """Acquire an exclusive manifest lock."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        absolute_path = lock_path.resolve()
        raise TranscriptionError(
            "別プロセスが処理中の可能性があります。"
            f"実行中でないことを確認後、このロックファイルを削除してください: {absolute_path}"
        ) from exc
    try:
        os.write(
            descriptor,
            f"pid={os.getpid()}\nstarted_at={now_iso8601()}\n".encode("utf-8"),
        )
    finally:
        os.close(descriptor)


def release_lock(lock_path: Path) -> None:
    """Release a lock previously acquired by this process."""
    try:
        lock_path.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise TranscriptionError(f"ロックファイルを削除できません: {lock_path}: {exc}") from exc


def _relative_command(command: list[str], manifest_dir: Path) -> list[str]:
    relative = list(command)
    try:
        input_index = relative.index("-i") + 1
        relative[input_index] = os.path.relpath(
            Path(relative[input_index]).resolve(), manifest_dir.resolve()
        )
        relative[-1] = os.path.relpath(
            Path(relative[-1]).resolve(), manifest_dir.resolve()
        )
    except (ValueError, IndexError):
        pass
    return relative


def build_chunks(
    source: Path,
    output_dir: Path,
    target_size_bytes: int,
    language: str | None = "ja",
    model: str = DEFAULT_MODEL,
) -> dict[str, Any]:
    """Split a long source and return a new pending manifest."""
    require_ffmpeg()
    output_dir.mkdir(parents=True, exist_ok=True)
    duration = probe_duration(source)
    source_size = source.stat().st_size
    source_sha256 = sha256_file(source)
    stem = source.stem
    ext = source.suffix
    chunk_dir = output_dir / f"{stem}.chunks"
    effective_target = target_size_bytes
    chunks: list[Path] = []
    command: list[str] = []
    chunk_seconds = 0
    successful_attempt = 0
    api_max_duration = MODEL_INFO[model]["api_max_duration_seconds"]
    retry_max_seconds = MODEL_INFO[model]["plan_max_chunk_seconds"]
    for attempt in range(1, MAX_SPLIT_ATTEMPTS + 1):
        chunk_seconds = min(
            retry_max_seconds,
            plan_chunk_seconds(source_size, duration, effective_target, model),
        )
        chunks, command = _run_split_audio(
            source, chunk_dir, stem, ext, chunk_seconds
        )
        chunk_durations = [probe_duration(path) for path in chunks]
        oversized = any(path.stat().st_size > MAX_FILE_SIZE for path in chunks)
        overlong = api_max_duration is not None and any(
            item > api_max_duration for item in chunk_durations
        )
        if not oversized and not overlong:
            successful_attempt = attempt
            break
        effective_target = int(effective_target * 0.8)
        if overlong:
            retry_max_seconds = max(MIN_CHUNK_SECONDS, int(chunk_seconds * 0.8))
    else:
        limit_detail = (
            f"またはモデルの音声時間上限（{api_max_duration}秒）"
            if api_max_duration is not None else ""
        )
        raise TranscriptionError(
            f"{MAX_SPLIT_ATTEMPTS}回分割してもchunkが25MB{limit_detail}を超えています。"
            "音声を手動で事前変換または分割してください。"
        )

    chunk_entries: list[dict[str, Any]] = []
    offset = 0.0
    for index, (audio_path, chunk_duration) in enumerate(zip(chunks, chunk_durations), start=1):
        chunk_id = f"c{index:03d}"
        raw_path = chunk_dir / f"{stem}.{chunk_id}.raw.json"
        chunk_entries.append(
            {
                "index": index,
                "id": chunk_id,
                "speaker_namespace": chunk_id,
                "audio_path": os.path.relpath(audio_path, output_dir),
                "audio_sha256": sha256_file(audio_path),
                "audio_size_bytes": audio_path.stat().st_size,
                "offset_seconds": offset,
                "duration_seconds": chunk_duration,
                "status": "pending",
                "raw_json_path": os.path.relpath(raw_path, output_dir),
                "started_at": None,
                "completed_at": None,
                "attempts": 0,
                "error": None,
            }
        )
        offset += chunk_duration

    timestamp = now_iso8601()
    api = {
        "model": model,
        "api_version": API_VERSION,
        "language_mode": "auto" if language is None else "single",
        "response_format": MODEL_INFO[model]["response_format"],
    }
    if language is not None:
        api["language"] = language
    if MODEL_INFO[model]["send_chunking_strategy"]:
        api["chunking_strategy"] = "auto"
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "tool": "transcribe.py",
        "created_at": timestamp,
        "updated_at": timestamp,
        "source": {
            "name": source.name,
            "size_bytes": source_size,
            "sha256": source_sha256,
            "duration_seconds": duration,
        },
        "split": {
            "mode": "time",
            "codec": "copy",
            "target_size_bytes": effective_target,
            "max_size_bytes": MAX_FILE_SIZE,
            "max_duration_seconds": api_max_duration,
            "plan_max_chunk_seconds": MODEL_INFO[model]["plan_max_chunk_seconds"],
            "chunk_seconds": chunk_seconds,
            "attempt": successful_attempt,
            "chunk_dir": os.path.relpath(chunk_dir, output_dir),
            "command": _relative_command(command, output_dir),
        },
        "api": api,
        "chunks": chunk_entries,
    }


def is_chunk_reusable(
    manifest_dir: Path,
    source_sha256: str,
    manifest: dict[str, Any],
    chunk: dict[str, Any],
) -> bool:
    """Return whether a completed chunk can safely be reused."""
    reusable = chunk.get("status") == "done"
    reusable = reusable and manifest.get("source", {}).get("sha256") == source_sha256
    if reusable:
        raw_path = manifest_dir / str(chunk.get("raw_json_path", ""))
        try:
            json.loads(raw_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            reusable = False
    if reusable:
        audio_path = manifest_dir / str(chunk.get("audio_path", ""))
        reusable = audio_path.is_file() and sha256_file(audio_path) == chunk.get(
            "audio_sha256"
        )
    if not reusable:
        chunk["status"] = "pending"
    return reusable


def find_segments(payload: Any) -> list[dict[str, Any]] | None:
    """Find a plausible diarization segment list without requiring one schema."""
    if not isinstance(payload, dict):
        return None
    for key in ("segments", "speaker_segments", "diarization_segments"):
        value = payload.get(key)
        if isinstance(value, list) and all(isinstance(item, dict) for item in value):
            return value
    for key in ("transcription", "result", "data"):
        nested = payload.get(key)
        found = find_segments(nested)
        if found is not None:
            return found
    return None


def first_value(mapping: dict[str, Any], keys: tuple[str, ...], default: Any) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return default


def transcript_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    text = payload.get("text")
    if isinstance(text, str):
        return text
    for key in ("transcription", "result", "data"):
        nested_text = transcript_text(payload.get(key))
        if nested_text:
            return nested_text
    return ""


def markdown_from_response(
    payload: Any, source_name: str, speaker_map: dict[str, str] | None = None
) -> str:
    lines = ["# Transcript", "", f"Source: {source_name}", ""]
    segments = find_segments(payload)
    if segments:
        for segment in segments:
            text = first_value(segment, ("text", "transcript", "content"), "")
            if not isinstance(text, str) or not text.strip():
                continue
            start = first_value(segment, ("start", "start_time", "start_seconds"), 0)
            speaker = first_value(
                segment, ("speaker", "speaker_id", "speaker_label", "label"), "Unknown"
            )
            speaker_id = str(speaker)
            display_name = (
                speaker_map.get(speaker_id, "") or speaker_id
                if speaker_map is not None
                else speaker_id
            )
            lines.extend(
                [f"## {format_timestamp(start)} {display_name}", "", text.strip(), ""]
            )
    else:
        lines.extend(
            [
                "> 話者分離情報が取得できませんでした（生JSONを確認してください）。",
                "",
                transcript_text(payload).strip() or "文字起こし本文を取得できませんでした。",
                "",
            ]
        )
    return "\n".join(lines)


def markdown_from_plain_response(payload: Any, source_name: str) -> str:
    """Render a non-diarized response without inventing speaker labels."""
    lines = ["# Transcript", "", f"Source: {source_name}", ""]
    segments = find_segments(payload)
    if segments:
        for segment in segments:
            text = first_value(segment, ("text", "transcript", "content"), "")
            if not isinstance(text, str) or not text.strip():
                continue
            start = first_value(segment, ("start", "start_time", "start_seconds"), None)
            if start is not None:
                lines.extend([f"## {format_timestamp(start)}", "", text.strip(), ""])
            else:
                lines.extend([text.strip(), ""])
    else:
        lines.extend([transcript_text(payload).strip(), ""])
    return "\n".join(lines)


def load_raw_json(input_path: Path) -> Any:
    if not input_path.is_file():
        raise TranscriptionError(f"raw JSONが見つかりません: {input_path}")
    try:
        return json.loads(input_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TranscriptionError(
            f"raw JSONの解析に失敗しました: {input_path}: {exc}"
        ) from exc


def speaker_ids(payload: Any) -> list[str]:
    """Return unique speaker identifiers in their first-seen order."""
    segments = find_segments(payload)
    if not segments:
        raise TranscriptionError("raw JSONにspeaker segmentが存在しません。")

    speakers: list[str] = []
    seen: set[str] = set()
    for segment in segments:
        speaker = first_value(
            segment, ("speaker", "speaker_id", "speaker_label", "label"), None
        )
        if speaker is None or not str(speaker).strip():
            continue
        speaker_id = str(speaker).strip()
        if speaker_id not in seen:
            speakers.append(speaker_id)
            seen.add(speaker_id)
    if not speakers:
        raise TranscriptionError("raw JSONにspeaker segmentが存在しません。")
    return speakers


def export_speakers(
    input_path: Path, payload: Any, output_dir: Path | None = None
) -> Path:
    output_path = derived_output_path(input_path, ".speakers.txt", output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    speakers = speaker_ids(payload)
    lines = ["# Speaker mapping"]
    merge = payload.get("merge") if isinstance(payload, dict) else None
    boundaries = merge.get("chunk_boundaries") if isinstance(merge, dict) else None
    if input_path.name.endswith(".merged.json") and isinstance(boundaries, list):
        ranges: dict[str, tuple[float, float]] = {}
        starts: dict[str, float] = {}
        ends: dict[str, float] = {}
        for boundary in boundaries:
            if not isinstance(boundary, dict):
                continue
            try:
                at_seconds = float(boundary.get("at_seconds", 0.0))
            except (TypeError, ValueError):
                continue
            from_id = str(boundary.get("from", ""))
            to_id = str(boundary.get("to", ""))
            starts.setdefault(from_id, 0.0 if not starts else at_seconds)
            ends[from_id] = at_seconds
            starts[to_id] = at_seconds
        try:
            total_duration = float(payload.get("duration", 0.0))
        except (TypeError, ValueError):
            total_duration = 0.0
        namespaces = [speaker.split("-", 1)[0] for speaker in speakers]
        for namespace in namespaces:
            start = starts.get(namespace, 0.0)
            end = ends.get(namespace, total_duration)
            ranges[namespace] = (start, end)
        previous_namespace: str | None = None
        for speaker in speakers:
            namespace = speaker.split("-", 1)[0]
            if namespace != previous_namespace:
                start, end = ranges.get(namespace, (0.0, total_duration))
                lines.append(
                    f"# {namespace} = {format_timestamp(start)} - {format_timestamp(end)}"
                )
                previous_namespace = namespace
            lines.append(f"{speaker}=")
    else:
        lines.extend(f"{speaker}=" for speaker in speakers)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def load_speaker_map(map_path: Path) -> dict[str, str]:
    if not map_path.is_file():
        raise TranscriptionError(f"speaker mapが見つかりません: {map_path}")
    try:
        lines = map_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        raise TranscriptionError(f"speaker mapを読み込めません: {map_path}: {exc}") from exc

    speaker_map: dict[str, str] = {}
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in line:
            raise TranscriptionError(
                f"speaker mapの{line_number}行目が不正です: '='が必要です。"
            )
        speaker_id, display_name = (part.strip() for part in line.split("=", 1))
        if not speaker_id:
            raise TranscriptionError(
                f"speaker mapの{line_number}行目が不正です: speaker IDが空です。"
            )
        if speaker_id in speaker_map:
            raise TranscriptionError(
                f"speaker mapの{line_number}行目でspeaker IDが重複しています: {speaker_id}"
            )
        speaker_map[speaker_id] = display_name
    return speaker_map


def write_named_markdown(
    input_path: Path,
    payload: Any,
    speaker_map: dict[str, str],
    output_dir: Path | None = None,
) -> Path:
    speaker_ids(payload)
    output_path = derived_output_path(input_path, ".transcript.named.md", output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        markdown_from_response(payload, input_path.name, speaker_map),
        encoding="utf-8-sig",
    )
    return output_path


def post_transcription(
    input_path: Path,
    config: dict[str, str],
    language: str | None = "ja",
    model: str = DEFAULT_MODEL,
    prompt: str | None = None,
) -> tuple[bytes, Any]:
    """POST one audio file and return the exact body bytes plus parsed JSON."""
    url = build_url(
        config["AZURE_FOUNDRY_ENDPOINT"], config["AZURE_FOUNDRY_DEPLOYMENT"]
    )
    headers = {"api-key": config["AZURE_FOUNDRY_API_KEY"]}
    model_info = MODEL_INFO[model]
    data = {
        "model": model,
        "response_format": model_info["response_format"],
    }
    if language is not None:
        data["language"] = language
    if model_info["send_chunking_strategy"]:
        data["chunking_strategy"] = "auto"
    if prompt:
        data["prompt"] = prompt

    try:
        with input_path.open("rb") as audio_file:
            response = requests.post(
                url,
                headers=headers,
                data=data,
                files={"file": (input_path.name, audio_file)},
                timeout=(30, 600),
            )
    except requests.RequestException as exc:
        detail = redact(
            str(exc),
            config["AZURE_FOUNDRY_API_KEY"],
            config["AZURE_FOUNDRY_ENDPOINT"],
            config["AZURE_FOUNDRY_DEPLOYMENT"],
        )
        raise TranscriptionError(
            f"Azureへの接続に失敗しました: {detail}\n"
            "確認事項: endpoint形式、ネットワーク、api-version、deployment設定"
        ) from exc

    raise_for_http_error(
        response,
        config["AZURE_FOUNDRY_API_KEY"],
        config["AZURE_FOUNDRY_ENDPOINT"],
        config["AZURE_FOUNDRY_DEPLOYMENT"],
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise TranscriptionError(
            f"HTTP {response.status_code} は成功しましたが、レスポンスをJSONとして解析できません。"
        ) from exc
    return response.content, payload


def _as_float(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def merge_chunk_results(
    manifest: dict[str, Any], manifest_dir: Path
) -> dict[str, Any]:
    """Merge immutable chunk raw responses into an absolute-time payload."""
    chunks = sorted(manifest.get("chunks", []), key=lambda item: item["index"])
    if not chunks or any(chunk.get("status") != "done" for chunk in chunks):
        raise TranscriptionError("全chunkがdoneになっていないため統合できません。")

    texts: list[str] = []
    merged_segments: list[dict[str, Any]] = []
    per_chunk_usage: list[dict[str, Any]] = []
    total_tokens: int | float = 0
    chunks_without_segments: list[str] = []
    for chunk in chunks:
        chunk_id = str(chunk["id"])
        raw_path = manifest_dir / str(chunk["raw_json_path"])
        payload = load_raw_json(raw_path)
        texts.append(transcript_text(payload))
        usage = payload.get("usage") if isinstance(payload, dict) else None
        per_chunk_usage.append({"chunk_id": chunk_id, "usage": usage})
        if isinstance(usage, dict):
            token_count = usage.get("total_tokens")
            if isinstance(token_count, (int, float)) and not isinstance(
                token_count, bool
            ):
                total_tokens += token_count

        segments = find_segments(payload)
        if not segments:
            chunks_without_segments.append(chunk_id)
            continue
        offset = _as_float(chunk.get("offset_seconds"))
        for segment in segments:
            original_start = first_value(
                segment, ("start", "start_time", "start_seconds"), 0.0
            )
            original_end = first_value(
                segment, ("end", "end_time", "end_seconds"), 0.0
            )
            original_speaker = first_value(
                segment,
                ("speaker", "speaker_id", "speaker_label", "label"),
                "Unknown",
            )
            original_id = segment.get("id", "")
            merged_segment = dict(segment)
            merged_segment.update(
                {
                    "start": offset + _as_float(original_start),
                    "end": offset + _as_float(original_end),
                    "speaker": f"{chunk_id}-{original_speaker}",
                    "id": f"{chunk_id}-{original_id}",
                    "chunk_index": chunk["index"],
                    "chunk_id": chunk_id,
                    "chunk_speaker": original_speaker,
                    "chunk_start": original_start,
                    "chunk_end": original_end,
                }
            )
            merged_segments.append(merged_segment)

    merged_segments.sort(key=lambda segment: _as_float(segment.get("start")))
    boundaries = [
        {
            "from": previous["id"],
            "to": current["id"],
            "at_seconds": current["offset_seconds"],
        }
        for previous, current in zip(chunks, chunks[1:])
    ]
    source = manifest.get("source", {})
    merge_metadata: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": now_iso8601(),
        "source_name": source.get("name", ""),
        "manifest": f"{Path(str(source.get('name', ''))).stem}.manifest.json",
        "chunk_count": len(chunks),
        "speaker_namespacing": True,
        "chunk_boundaries": boundaries,
    }
    if chunks_without_segments:
        merge_metadata["chunks_without_segments"] = chunks_without_segments
    return {
        "text": "\n".join(texts),
        "task": "transcribe",
        "duration": source.get("duration_seconds"),
        "segments": merged_segments,
        "usage": {
            "type": "aggregated",
            "total_tokens": total_tokens,
            "per_chunk": per_chunk_usage,
        },
        "merge": merge_metadata,
    }


def markdown_with_chunk_boundaries(
    payload: dict[str, Any], source_name: str, diarization: bool = True
) -> str:
    """Render with the existing formatter and insert chronological boundaries."""
    markdown_renderer = markdown_from_response if diarization else markdown_from_plain_response
    base_markdown = markdown_renderer(payload, source_name)
    segments = find_segments(payload)
    merge = payload.get("merge")
    boundaries = merge.get("chunk_boundaries", []) if isinstance(merge, dict) else []
    chunks_without_segments = (
        merge.get("chunks_without_segments", []) if isinstance(merge, dict) else []
    )
    valid_boundaries = [
        boundary
        for boundary in boundaries
        if isinstance(boundary, dict) and "at_seconds" in boundary
    ]
    if not valid_boundaries:
        return base_markdown
    if not segments:
        comments = [
            f"<!-- chunk boundary: {item.get('from')} -> {item.get('to')} @ "
            f"{format_timestamp(item.get('at_seconds', 0))} -->"
            for item in valid_boundaries
        ]
        return base_markdown + "\n" + "\n".join(comments) + "\n"

    rendered_segments: list[dict[str, Any]] = []
    for segment in segments:
        text = first_value(segment, ("text", "transcript", "content"), "")
        if isinstance(text, str) and text.strip():
            rendered_segments.append(segment)
    if not rendered_segments:
        return base_markdown

    lines = ["# Transcript", "", f"Source: {source_name}", ""]
    if diarization and chunks_without_segments:
        chunk_list = ", ".join(str(item) for item in chunks_without_segments)
        lines.extend(
            [
                f"> 話者分離segmentを取得できないchunkがあります: {chunk_list}",
                "",
            ]
        )
    boundary_index = 0
    for segment in rendered_segments:
        segment_start = _as_float(
            first_value(segment, ("start", "start_time", "start_seconds"), 0)
        )
        while boundary_index < len(valid_boundaries) and _as_float(
            valid_boundaries[boundary_index].get("at_seconds")
        ) <= segment_start:
            boundary = valid_boundaries[boundary_index]
            lines.extend(
                [
                    f"<!-- chunk boundary: {boundary.get('from')} -> {boundary.get('to')} @ "
                    f"{format_timestamp(boundary.get('at_seconds', 0))} -->",
                    "",
                ]
            )
            boundary_index += 1
        segment_markdown = markdown_renderer({"segments": [segment]}, source_name)
        lines.extend(segment_markdown.splitlines()[4:])
    while boundary_index < len(valid_boundaries):
        boundary = valid_boundaries[boundary_index]
        lines.extend(
            [
                f"<!-- chunk boundary: {boundary.get('from')} -> {boundary.get('to')} @ "
                f"{format_timestamp(boundary.get('at_seconds', 0))} -->",
                "",
            ]
        )
        boundary_index += 1
    return "\n".join(lines)


def write_merged_outputs(
    source: Path,
    output_dir: Path,
    manifest: dict[str, Any],
    merged_payload: dict[str, Any],
    diarization: bool = True,
) -> tuple[Path, Path]:
    """Write the merged JSON (no BOM) and transcript Markdown (with BOM)."""
    merged_path = output_dir / f"{source.stem}.merged.json"
    markdown_path = output_dir / f"{source.stem}.transcript.md"
    merged_path.write_text(
        json.dumps(merged_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(
        markdown_with_chunk_boundaries(merged_payload, source.name, diarization),
        encoding="utf-8-sig",
    )
    return merged_path, markdown_path


def write_transcription_metadata(
    input_path: Path,
    output_dir: Path | None,
    language: str | None,
    model: str,
    raw_path: Path,
    markdown_path: Path,
    prompt: str | None = None,
) -> Path:
    """Write metadata for a single-file transcription without a BOM."""
    metadata_path = derived_output_path(input_path, ".meta.json", output_dir)
    try:
        tool_version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        tool_version = "unknown"
    metadata = {
        "schema_version": 2,
        "tool": "transcribe.py",
        "tool_version": tool_version or "unknown",
        "executed_at": now_iso8601(),
        "input": {
            "name": input_path.name,
            "size_bytes": input_path.stat().st_size,
            "sha256": sha256_file(input_path),
        },
        "api": {
            "type": "azure_openai_transcription",
            "model": model,
            "api_version": API_VERSION,
            "language_mode": "auto" if language is None else "single",
            "response_format": MODEL_INFO[model]["response_format"],
            "diarization_available": MODEL_INFO[model]["diarization"],
        },
        "outputs": {
            "raw_json": raw_path.name,
            "transcript_markdown": markdown_path.name,
        },
    }
    if language is not None:
        metadata["api"]["language"] = language
    if MODEL_INFO[model]["send_chunking_strategy"]:
        metadata["api"]["chunking_strategy"] = "auto"
    if prompt is not None:
        metadata["api"]["prompt"] = prompt
    try:
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise TranscriptionError(
            f"文字起こしmetadataの保存に失敗しました: {metadata_path}: {exc}"
        ) from exc
    return metadata_path


def transcribe(
    input_path: Path,
    config: dict[str, str],
    output_dir: Path | None = None,
    language: str | None = "ja",
    model: str = DEFAULT_MODEL,
    prompt: str | None = None,
) -> tuple[Path, Path]:
    response_bytes, payload = post_transcription(
        input_path, config, language=language, model=model, prompt=prompt
    )

    raw_path, markdown_path = output_paths(input_path, output_dir)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(response_bytes)
    markdown_path.write_text(
        (markdown_from_response if MODEL_INFO[model]["diarization"] else markdown_from_plain_response)(
            payload, input_path.name
        ),
        encoding="utf-8-sig",
    )
    write_transcription_metadata(
        input_path,
        output_dir,
        language,
        model,
        raw_path,
        markdown_path,
        prompt=prompt,
    )
    return raw_path, markdown_path


def process_chunks(
    manifest_path: Path,
    manifest: dict[str, Any],
    source_sha256: str,
    config: dict[str, str],
) -> None:
    """Sequentially transcribe pending chunks, saving state around each POST."""
    manifest_dir = manifest_path.parent
    chunks = sorted(manifest["chunks"], key=lambda item: item["index"])
    total = len(chunks)
    for chunk in chunks:
        chunk_id = str(chunk["id"])
        if is_chunk_reusable(manifest_dir, source_sha256, manifest, chunk):
            print(f"[{chunk['index']}/{total}] {chunk_id} 成功済みのため再利用します。")
            continue
        save_manifest(manifest_path, manifest)
        start = _as_float(chunk.get("offset_seconds"))
        end = start + _as_float(chunk.get("duration_seconds"))
        print(
            f"[{chunk['index']}/{total}] {chunk_id} "
            f"({format_timestamp(start)}-{format_timestamp(end)}) 送信中..."
        )
        chunk["status"] = "in_progress"
        chunk["started_at"] = now_iso8601()
        chunk["completed_at"] = None
        chunk["attempts"] = int(chunk.get("attempts", 0)) + 1
        chunk["error"] = None
        save_manifest(manifest_path, manifest)
        audio_path = manifest_dir / str(chunk["audio_path"])
        raw_path = manifest_dir / str(chunk["raw_json_path"])
        try:
            api_settings = manifest.get("api", {})
            language = (
                None
                if api_settings.get("language_mode") == "auto"
                else api_settings.get("language", "ja")
            )
            model = api_settings.get("model", DEFAULT_MODEL)
            response_bytes, _ = post_transcription(
                audio_path, config, language=language, model=model
            )
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(response_bytes)
            chunk["status"] = "done"
            chunk["completed_at"] = now_iso8601()
            chunk["error"] = None
            save_manifest(manifest_path, manifest)
        except (TranscriptionError, OSError) as exc:
            detail = redact(
                str(exc),
                config["AZURE_FOUNDRY_API_KEY"],
                config["AZURE_FOUNDRY_ENDPOINT"],
                config["AZURE_FOUNDRY_DEPLOYMENT"],
            )
            chunk["status"] = "failed"
            chunk["completed_at"] = None
            chunk["error"] = detail
            save_manifest(manifest_path, manifest)
            completed = sum(item.get("status") == "done" for item in chunks)
            print(
                f"成功済み: {completed}/{total} chunk。"
                "同じコマンドで再実行すると続きから処理します。",
                file=sys.stderr,
            )
            raise TranscriptionError(detail) from exc


def print_split_summary(manifest: dict[str, Any], manifest_path: Path) -> None:
    """Print the deterministic result of the split phase."""
    chunks = manifest["chunks"]
    total_duration = sum(_as_float(item.get("duration_seconds")) for item in chunks)
    print(f"chunk数: {len(chunks)}")
    print(f"合計時間: {format_timestamp(total_duration)} ({total_duration:.3f} seconds)")
    print(f"chunk_seconds: {manifest['split']['chunk_seconds']}")
    print(f"出力先: {manifest_path.parent / manifest['split']['chunk_dir']}")
    print(f"manifest: {manifest_path}")


def run_long_audio(
    source: Path,
    output_dir: Path,
    target_size_bytes: int,
    split_only: bool,
    config: dict[str, str] | None,
    language: str | None = "ja",
    model: str = DEFAULT_MODEL,
) -> tuple[Path, Path] | None:
    """Run locked split/resume/transcribe/merge processing for oversized audio."""
    require_ffmpeg()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / f"{source.stem}.manifest.json"
    lock_path = output_dir / f"{source.stem}.manifest.lock"
    acquire_lock(lock_path)
    try:
        source_sha256 = sha256_file(source)
        if manifest_path.is_file():
            manifest = load_manifest(manifest_path)
        else:
            manifest = build_chunks(source, output_dir, target_size_bytes, language, model)
            save_manifest(manifest_path, manifest)
        if manifest.get("source", {}).get("sha256") == source_sha256:
            manifest_api = manifest.get("api", {})
            manifest_language_mode = manifest_api.get("language_mode", "single")
            language_mode = "auto" if language is None else "single"
            manifest_language = manifest_api.get("language")
            if (
                manifest_language_mode != language_mode
                or (language_mode == "single" and manifest_language != language)
            ):
                raise TranscriptionError(
                    "既存manifestの言語設定"
                    f"({manifest_language_mode}: {manifest_language})と指定言語設定"
                    f"({language_mode}: {language})が一致しません。"
                    "同じ言語で再実行するか、別の --output-dir を指定してください。"
                )
            manifest_model = manifest.get("api", {}).get("model", DEFAULT_MODEL)
            if manifest_model != model:
                raise TranscriptionError(
                    "既存manifestのモデル設定"
                    f"({manifest_model})と指定モデル({model})が一致しません。"
                    "同じモデルで再実行するか、別の --output-dir を指定してください。"
                )
            api_max_duration = MODEL_INFO[model]["api_max_duration_seconds"]
            if api_max_duration is not None:
                for chunk in manifest.get("chunks", []):
                    chunk_duration = _as_float(chunk.get("duration_seconds"))
                    if chunk.get("status") != "done" and chunk_duration > api_max_duration:
                        raise TranscriptionError(
                            f"既存manifestの未完了chunk {chunk.get('id')} は"
                            f"{chunk_duration:g}秒で、モデルの上限{api_max_duration}秒を超えています。"
                            "新しい --output-dir を指定して再実行してください。"
                            "既存の成功済みchunk・raw JSON・manifestは残ります。"
                        )
        else:
            manifest = build_chunks(source, output_dir, target_size_bytes, language, model)
            save_manifest(manifest_path, manifest)

        if split_only:
            print_split_summary(manifest, manifest_path)
            return None
        if config is None:
            raise TranscriptionError("API設定が読み込まれていません。")
        process_chunks(manifest_path, manifest, source_sha256, config)
        merged_payload = merge_chunk_results(manifest, output_dir)
        return write_merged_outputs(
            source, output_dir, manifest, merged_payload, MODEL_INFO[model]["diarization"]
        )
    finally:
        release_lock(lock_path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw_arguments = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Azure Foundryで音声を文字起こしし、raw JSONとMarkdownを保存します。"
    )
    parser.add_argument("input_file", type=Path, help="音声ファイルまたはraw JSON")
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="出力先ディレクトリ（未指定時は実行時のカレントディレクトリ）",
    )
    parser.add_argument(
        "--auto-split",
        action="store_true",
        help="25MB超の音声をffmpegで自動分割して処理する",
    )
    parser.add_argument(
        "--target-size-mb",
        type=int,
        default=20,
        help="分割時の1chunkの目標サイズMB（既定: 20、--auto-split必須）",
    )
    language_group = parser.add_mutually_exclusive_group()
    language_group.add_argument(
        "--language",
        type=str,
        default="ja",
        help="ISO 639-1の2文字言語コード（既定: ja）",
    )
    language_group.add_argument(
        "--auto-detect-language",
        action="store_true",
        help="language欄を送信せずAPIの自動言語判定を使う（gpt-transcribeのみ）",
    )
    parser.add_argument(
        "--model",
        choices=sorted(MODEL_INFO.keys()),
        default=DEFAULT_MODEL,
        help=(
            "文字起こしモデルを選択する（既定: gpt-4o-transcribe-diarize）。"
            "gpt-transcribe は話者分離非対応の多言語原言語文字起こし経路。"
        ),
    )
    parser.add_argument(
        "--split-only",
        action="store_true",
        help="分割とmanifest生成のみ行いAPI送信しない（--auto-split必須）",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--export-speakers",
        action="store_true",
        help="raw JSONからspeaker mapの雛形を出力する",
    )
    mode.add_argument(
        "--speaker-map",
        type=Path,
        help="speaker mapを読み込み、実名付きMarkdownを出力する",
    )
    mode.add_argument(
        "--annotate-speaker-matches",
        type=Path,
        help="merged JSONとspeaker mapへchunk間speaker matching候補を追記する",
    )
    prompt_group = parser.add_mutually_exclusive_group()
    prompt_group.add_argument(
        "--prompt",
        type=str,
        help="Azure APIのprompt欄に渡す短い誘導テキスト（--auto-splitと併用不可）",
    )
    prompt_group.add_argument(
        "--prompt-file",
        type=Path,
        help="--promptの内容をUTF-8テキストファイルから読み込む（--auto-splitと併用不可）",
    )
    parser.add_argument(
        "--suggest-speaker-matches",
        action="store_true",
        help="speaker map雛形の出力後にchunk間speaker matching候補を追記する",
    )
    parser.add_argument(
        "--speaker-auto-threshold", type=float, default=0.75,
        help="speaker matchingの自動記入しきい値（既定: 0.75）",
    )
    parser.add_argument(
        "--speaker-suggest-threshold", type=float, default=0.60,
        help="speaker matchingの候補表示しきい値（既定: 0.60）",
    )
    parser.add_argument(
        "--speaker-auto-margin", type=float, default=0.10,
        help="speaker matchingの自動記入に必要な1位と2位の差（既定: 0.10）",
    )
    args = parser.parse_args(raw_arguments)
    target_was_explicit = any(
        item == "--target-size-mb" or item.startswith("--target-size-mb=")
        for item in raw_arguments
    )
    if not args.auto_split and target_was_explicit:
        parser.error("--target-size-mb は --auto-split と一緒に指定してください。")
    if not args.auto_split and args.split_only:
        parser.error("--split-only は --auto-split と一緒に指定してください。")
    if args.auto_detect_language:
        args.language = None
    if args.language is not None and not re.fullmatch(r"[a-z]{2}", args.language):
        parser.error("--language は小文字ISO 639-1の2文字コードで指定してください。")
    language_was_explicit = any(
        item == "--language" or item.startswith("--language=")
        for item in raw_arguments
    )
    if language_was_explicit and (
        args.export_speakers
        or args.speaker_map is not None
        or args.annotate_speaker_matches is not None
    ):
        parser.error("--language は音声ファイルを直接処理する場合のみ指定してください。")
    if args.auto_detect_language and (
        args.export_speakers
        or args.speaker_map is not None
        or args.annotate_speaker_matches is not None
    ):
        parser.error("--auto-detect-language は音声ファイルを直接処理する場合のみ指定してください。")
    if args.auto_detect_language and args.model != "gpt-transcribe":
        parser.error("--auto-detect-language は --model gpt-transcribe と一緒に指定してください。")
    model_was_explicit = any(
        item == "--model" or item.startswith("--model=") for item in raw_arguments
    )
    if model_was_explicit and (
        args.export_speakers
        or args.speaker_map is not None
        or args.annotate_speaker_matches is not None
    ):
        parser.error("--model は音声ファイルを直接処理する場合のみ指定してください。")
    if (args.prompt is not None or args.prompt_file is not None) and (
        args.export_speakers
        or args.speaker_map is not None
        or args.annotate_speaker_matches is not None
    ):
        parser.error("--prompt / --prompt-file は音声ファイルを直接処理する場合のみ指定してください。")
    if (args.prompt is not None or args.prompt_file is not None) and args.auto_split:
        parser.error("--prompt / --prompt-file は --auto-split と併用できません。")
    if args.prompt is not None and not args.prompt.strip():
        parser.error("--prompt の内容が空です。")
    threshold_was_explicit = any(
        item in ("--speaker-auto-threshold", "--speaker-suggest-threshold", "--speaker-auto-margin")
        or item.startswith("--speaker-auto-threshold=")
        or item.startswith("--speaker-suggest-threshold=")
        or item.startswith("--speaker-auto-margin=")
        for item in raw_arguments
    )
    if args.suggest_speaker_matches and not args.export_speakers:
        parser.error("--suggest-speaker-matches は --export-speakers と一緒に指定してください。")
    if threshold_was_explicit and not (
        args.suggest_speaker_matches or args.annotate_speaker_matches is not None
    ):
        parser.error(
            "--speaker-auto-threshold / --speaker-suggest-threshold / --speaker-auto-margin は "
            "--suggest-speaker-matches または --annotate-speaker-matches と一緒に指定してください。"
        )
    if args.speaker_suggest_threshold >= args.speaker_auto_threshold:
        parser.error("--speaker-suggest-threshold は --speaker-auto-threshold 未満にしてください。")
    if not 0.0 <= args.speaker_auto_margin <= 1.0:
        parser.error("--speaker-auto-margin は 0.0 以上 1.0 以下にしてください。")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.export_speakers:
            payload = load_raw_json(args.input_file)
            speakers_path = export_speakers(
                args.input_file, payload, output_dir=args.output_dir
            )
            if args.suggest_speaker_matches:
                if not args.input_file.name.endswith(".merged.json"):
                    raise TranscriptionError(
                        "--suggest-speaker-matches は .merged.json を入力に指定してください。"
                    )
                manifest_path = args.input_file.parent / f"{raw_json_stem(args.input_file)}.manifest.json"
                if not manifest_path.is_file():
                    raise TranscriptionError(
                        f"chunk比較に必要なmanifestが見つかりません: {manifest_path}"
                    )
                from speaker_matching import annotate_speaker_matches
                annotate_speaker_matches(
                    args.input_file, speakers_path, manifest_path,
                    args.speaker_auto_threshold, args.speaker_suggest_threshold,
                    args.speaker_auto_margin,
                    error_class=TranscriptionError, require_ffmpeg_fn=require_ffmpeg,
                )
            print(f"話者マッピング: {speakers_path}")
            return 0
        if args.speaker_map is not None:
            payload = load_raw_json(args.input_file)
            speaker_map = load_speaker_map(args.speaker_map)
            markdown_path = write_named_markdown(
                args.input_file, payload, speaker_map, output_dir=args.output_dir
            )
            print(f"実名付きMarkdown: {markdown_path}")
            return 0
        if args.annotate_speaker_matches is not None:
            if not args.input_file.name.endswith(".merged.json"):
                raise TranscriptionError(
                    "--annotate-speaker-matches は .merged.json を入力に指定してください。"
                )
            manifest_path = args.input_file.parent / f"{raw_json_stem(args.input_file)}.manifest.json"
            if not manifest_path.is_file():
                raise TranscriptionError(
                    f"chunk比較に必要なmanifestが見つかりません: {manifest_path}"
                )
            from speaker_matching import annotate_speaker_matches
            annotate_speaker_matches(
                args.input_file, args.annotate_speaker_matches, manifest_path,
                args.speaker_auto_threshold, args.speaker_suggest_threshold,
                args.speaker_auto_margin,
                error_class=TranscriptionError, require_ffmpeg_fn=require_ffmpeg,
            )
            print(f"話者マッピング: {args.annotate_speaker_matches}")
            return 0

        validate_input(args.input_file, allow_oversize=args.auto_split)
        if args.language is not None and args.language not in VALIDATED_LANGUAGES[args.model]:
            print(
                "情報: --model "
                f"{args.model} で --language {args.language} はこのプロジェクトではまだ実データで"
                "検証されていません。"
            )
        size = args.input_file.stat().st_size
        duration_split = (
            args.auto_split
            and size <= MAX_FILE_SIZE
            and MODEL_INFO[args.model]["api_max_duration_seconds"] is not None
            and probe_duration(args.input_file) > MODEL_INFO[args.model]["plan_max_chunk_seconds"]
        )
        if args.auto_split and (size > MAX_FILE_SIZE or duration_split):
            destination = args.output_dir if args.output_dir is not None else Path.cwd()
            config = None if args.split_only else load_config(args.model)
            result = run_long_audio(
                args.input_file,
                destination,
                args.target_size_mb * 1024 * 1024,
                args.split_only,
                config,
                args.language,
                args.model,
            )
            if result is None:
                return 0
            merged_path, markdown_path = result
            print(f"統合JSON: {merged_path}")
            print(f"Markdown: {markdown_path}")
            return 0
        if args.auto_split:
            api_max_duration = MODEL_INFO[args.model]["api_max_duration_seconds"]
            if api_max_duration is None:
                print("入力ファイルは25MB以下のため分割は不要です。")
            else:
                plan_max_chunk_seconds = MODEL_INFO[args.model]["plan_max_chunk_seconds"]
                print(
                    f"入力ファイルは25MB以下かつ{plan_max_chunk_seconds}秒以下のため分割は不要です。"
                )
            if args.split_only:
                return 0

        config = load_config(args.model)
        prompt_text: str | None = None
        if args.prompt is not None:
            prompt_text = args.prompt
        elif args.prompt_file is not None:
            try:
                prompt_text = args.prompt_file.read_text(encoding="utf-8").rstrip("\n")
            except OSError as exc:
                raise TranscriptionError(
                    f"--prompt-file の読み込みに失敗しました: {args.prompt_file}: {exc}"
                ) from exc
            if not prompt_text.strip():
                raise TranscriptionError(f"--prompt-file の内容が空です: {args.prompt_file}")
        raw_path, markdown_path = transcribe(
            args.input_file,
            config,
            output_dir=args.output_dir,
            language=args.language,
            model=args.model,
            prompt=prompt_text,
        )
    except TranscriptionError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1

    print(f"生JSON: {raw_path}")
    print(f"Markdown: {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
