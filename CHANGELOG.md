# Changelog

All notable changes to this project will be documented in this file.

The project follows [Semantic Versioning](https://semver.org/).

## [1.2.0] - 2026-08-22

### Changed

- Recalibrated local speaker matching with top-2 per-name scoring, a 0.10 auto-assignment margin, and defaults of 0.75 for auto assignment and 0.60 for suggestions.
- Pack short same-speaker segments into six-second samples without mixing audio ranges, and discard insufficient leftovers.
- Allow non-auto candidates to receive peer suggestions even when human-confirmed references exist.
- Reorganized the Japanese and English documentation into concise README entry points and task-focused guides for installation, basic usage, diarization, speaker matching, and development.

### Added

- Added `--speaker-auto-margin` and the offline `evaluate_speaker_matching.py` calibration utility.

## [1.1.0] - 2026-08-22

### Added

- Local SpeechBrain ECAPA-TDNN assisted cross-chunk speaker matching through `--suggest-speaker-matches` and `--annotate-speaker-matches`.
- Provenance comments for suggestions (`# speaker-match:`) and auto-filled names (`# speaker-auto:`), with human-confirmed names as the only reusable references.

## [1.0.0] - 2026-08-22

### Added

- Azure OpenAI / Microsoft Foundry `gpt-4o-transcribe-diarize` transcription CLI (`transcribe.py`).
- Speaker-diarized transcription output: raw API response (`*.raw.json`) and Markdown transcript (`*.transcript.md`).
- Automatic splitting (`--auto-split`) for audio files exceeding the 25 MB API request limit, using `ffmpeg -f segment -c copy`, with an adjustable per-chunk target size (`--target-size-mb`) and a split-without-upload mode (`--split-only`).
- Manifest-tracked (`*.manifest.json`), sequential per-chunk transcription with resume support for previously completed chunks.
- Merge of chunk results into a single `*.merged.json` with chunk-namespaced speaker IDs and adjusted timestamps, plus a merged `*.transcript.md` with chunk-boundary markers.
- Speaker-map export (`--export-speakers`) and named-transcript generation (`--speaker-map`) producing `*.transcript.named.md` without modifying raw or merged JSON.
- Japanese and English documentation (`README-ja.md`, `README.md`).
