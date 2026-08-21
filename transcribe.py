#!/usr/bin/env python3
"""Minimal Azure Foundry transcription connectivity test."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import requests
from dotenv import load_dotenv


API_VERSION = "2025-04-01-preview"
MODEL = "gpt-4o-transcribe-diarize"
MAX_FILE_SIZE = 25 * 1024 * 1024
PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_ROOT / "output"
REQUIRED_ENV_VARS = (
    "AZURE_FOUNDRY_ENDPOINT",
    "AZURE_FOUNDRY_API_KEY",
    "AZURE_FOUNDRY_DEPLOYMENT",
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


def output_paths(input_path: Path) -> tuple[Path, Path]:
    """Return raw JSON and Markdown output paths for an input file."""
    return (
        OUTPUT_DIR / f"{input_path.stem}.raw.json",
        OUTPUT_DIR / f"{input_path.stem}.transcript.md",
    )


def load_config() -> dict[str, str]:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        raise TranscriptionError(
            ".env が見つかりません。.env.example をコピーして設定してください。"
        )

    load_dotenv(env_path)
    missing = [name for name in REQUIRED_ENV_VARS if not os.getenv(name, "").strip()]
    if missing:
        raise TranscriptionError(
            ".env の必須項目が未設定です: " + ", ".join(missing)
        )

    config = {name: os.environ[name].strip() for name in REQUIRED_ENV_VARS}
    parsed = urlparse(config["AZURE_FOUNDRY_ENDPOINT"])
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise TranscriptionError(
            "AZURE_FOUNDRY_ENDPOINT は https://<resource-host> 形式で設定してください。"
        )
    return config


def validate_input(input_path: Path) -> None:
    if not input_path.is_file():
        raise TranscriptionError(f"入力ファイルが見つかりません: {input_path}")
    size = input_path.stat().st_size
    if size > MAX_FILE_SIZE:
        raise TranscriptionError(
            f"入力ファイルが25MB上限を超えています ({size} bytes)。分割処理は未実装です。"
        )


def build_url(endpoint: str, deployment: str) -> str:
    deployment_id = quote(deployment, safe="")
    return (
        f"{endpoint.rstrip('/')}/openai/deployments/{deployment_id}"
        f"/audio/transcriptions?api-version={API_VERSION}"
    )


def redact(text: str, secret: str, endpoint: str) -> str:
    safe_text = text.replace(secret, "***") if secret else text
    return safe_text.replace(endpoint.rstrip("/"), "<AZURE_FOUNDRY_ENDPOINT>")


def azure_error_message(response: requests.Response) -> str:
    try:
        body = response.json()
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if body.get("message"):
                return str(body["message"])
    except ValueError:
        pass
    return response.text.strip()[:2000] or "Azureからエラー詳細が返されませんでした。"


def raise_for_http_error(
    response: requests.Response, api_key: str, endpoint: str
) -> None:
    if response.status_code < 400:
        return

    status = response.status_code
    detail = redact(azure_error_message(response), api_key, endpoint)
    if status in (401, 403):
        guidance = "認証ヘッダー api-key とAPIキーの権限を確認してください。"
    elif status == 404:
        guidance = (
            "Endpointのホスト形式、URLパス、デプロイ名、api-versionを確認してください。"
        )
    elif status == 429:
        guidance = "レート制限またはクォータを確認し、時間を置いて再試行してください。"
    elif 400 <= status < 500:
        guidance = (
            "endpoint形式、api-version、deployment設定、model/form項目を確認してください。"
        )
    else:
        guidance = "Azure側のサービス状態を確認し、時間を置いて再試行してください。"
    raise TranscriptionError(f"HTTP {status}: {detail}\n確認事項: {guidance}")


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


def markdown_from_response(payload: Any, source_name: str) -> str:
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
            lines.extend(
                [f"## {format_timestamp(start)} {speaker}", "", text.strip(), ""]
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


def transcribe(input_path: Path, config: dict[str, str]) -> tuple[Path, Path]:
    url = build_url(
        config["AZURE_FOUNDRY_ENDPOINT"], config["AZURE_FOUNDRY_DEPLOYMENT"]
    )
    headers = {"api-key": config["AZURE_FOUNDRY_API_KEY"]}
    data = {
        "model": MODEL,
        "language": "ja",
        "response_format": "diarized_json",
    }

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
        )
        raise TranscriptionError(
            f"Azureへの接続に失敗しました: {detail}\n"
            "確認事項: endpoint形式、ネットワーク、api-version、deployment設定"
        ) from exc

    raise_for_http_error(
        response,
        config["AZURE_FOUNDRY_API_KEY"],
        config["AZURE_FOUNDRY_ENDPOINT"],
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise TranscriptionError(
            f"HTTP {response.status_code} は成功しましたが、レスポンスをJSONとして解析できません。"
        ) from exc

    raw_path, markdown_path = output_paths(input_path)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(response.content)
    markdown_path.write_text(
        markdown_from_response(payload, input_path.name), encoding="utf-8-sig"
    )
    return raw_path, markdown_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Azure Foundryで音声を文字起こしし、raw JSONとMarkdownを保存します。"
    )
    parser.add_argument("audio_file", type=Path, help="25MB以下の音声ファイル")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config()
        validate_input(args.audio_file)
        raw_path, markdown_path = transcribe(args.audio_file, config)
    except TranscriptionError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1

    print(f"生JSON: {raw_path}")
    print(f"Markdown: {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
