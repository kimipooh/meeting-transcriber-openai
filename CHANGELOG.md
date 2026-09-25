# Changelog

All notable changes to this repository will be documented in this file.

The project follows [Semantic Versioning](https://semver.org/).

## [1.4.0] - 2026-09-25

### Fixed

- Plan diarized chunks at no more than 1200 seconds and verify their ffprobe durations against the 1500-second API limit before upload; split smaller long inputs under `--auto-split`, preserve overlong unfinished manifests, clarify duration-limit HTTP 400 errors, and report both size and planned duration when no split is needed.

### Added

- Added `--auto-detect-language` for `gpt-transcribe`, omitting language parameters from API requests and recording `language_mode` in single-file metadata and long-audio manifests.
- Added opt-in `--prompt` and `--prompt-file` transcription guidance, including prompt metadata and validation for incompatible or empty inputs.
- Added an anonymized September 10, 2026 experiment record documenting rejected Lao language parameters, unreliable script-only prompt results, and a Vietnamese `vi` auto-detection result requiring expert review before research use.

## [1.3.0] - 2026-08-23

### Added

- Added `--language` for lowercase ISO 639-1 input-language hints (default `ja`); it does not fix the output language.
- Added `--model` for the diarizing default `gpt-4o-transcribe-diarize` and non-diarizing `gpt-transcribe` multilingual transcription option.
- Added separate Azure / Microsoft Foundry deployment configuration for `gpt-transcribe` through `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT`, alongside `AZURE_FOUNDRY_DEPLOYMENT` for the default model.
- Added single-file `*.meta.json` language/model metadata and language/model recording in long-audio manifests.

### Changed

- `gpt-transcribe` writes plain JSON transcript output without diarization-specific request parameters; speaker post-processing options safely report an error for that model.
- Long-audio resume now checks both the requested language and model (as well as the existing source SHA check) and stops on a mismatch.
- The existing v1.2.0 default behavior and diarization workflow remain compatible and unchanged.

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
