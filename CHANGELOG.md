# Changelog

All notable changes to this project will be documented in this file.

The project follows [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-08-22

### Added

- Azure OpenAI / Microsoft Foundry `gpt-4o-transcribe-diarize` transcription CLI (`transcribe.py`).
- Speaker-diarized transcription output: raw API response (`*.raw.json`) and Markdown transcript (`*.transcript.md`).
- Automatic splitting (`--auto-split`) for audio files exceeding the 25 MB API request limit, using `ffmpeg -f segment -c copy`, with an adjustable per-chunk target size (`--target-size-mb`) and a split-without-upload mode (`--split-only`).
- Manifest-tracked (`*.manifest.json`), sequential per-chunk transcription with resume support for previously completed chunks.
- Merge of chunk results into a single `*.merged.json` with chunk-namespaced speaker IDs and adjusted timestamps, plus a merged `*.transcript.md` with chunk-boundary markers.
- Speaker-map export (`--export-speakers`) and named-transcript generation (`--speaker-map`) producing `*.transcript.named.md` without modifying raw or merged JSON.
- Japanese and English documentation (`README-ja.md`, `README.md`).
