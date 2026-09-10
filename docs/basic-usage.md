# Basic usage

## Simplest transcription

With the environment configured, provide an audio file.

```bash
python transcribe.py meeting.m4a
```

The input is an audio file accepted by the Azure API. A normal input must be 25 MB or smaller. For larger audio, use `--auto-split` described in [speaker diarization and long audio](speaker-diarization.md).

## Outputs

The default output directory is the current working directory, not the location of `transcribe.py`.

```text
meeting.raw.json
meeting.transcript.md
meeting.meta.json
```

- `*.raw.json` is the unmodified Azure API response and the source of truth for reprocessing and verification.
- `*.transcript.md` is the normal transcript, using speaker IDs and start times when diarized segments are available.
- `*.meta.json` is generated for the single-file transcription path and records the input, API settings, and output filenames.

Use `--output-dir` to choose a destination; a missing directory is created.

```bash
python transcribe.py meeting.m4a --output-dir results
```

## Reprocess saved JSON

Without making another API call, export a speaker map from raw JSON or create a named Markdown transcript from an edited map.

```bash
python transcribe.py meeting.raw.json --export-speakers
python transcribe.py meeting.raw.json --speaker-map meeting.speakers.txt
```

These post-processing operations never change the raw JSON or original `*.transcript.md`. For long audio, use `meeting.merged.json` as input.

## Common basic options

| Option | Purpose | Default |
| --- | --- | --- |
| `--output-dir OUTPUT_DIR` | Select the output directory | Current working directory at invocation |
| `--auto-split` | Explicitly split and process audio over 25 MB | Disabled |
| `--target-size-mb TARGET_SIZE_MB` | Set the target chunk size; requires `--auto-split` | `20` |
| `--split-only` | Only split and create a manifest, without an API request; requires `--auto-split` | Disabled |
| `--language LANG` | Set a lowercase two-letter ISO 639-1 input language code | `ja` |
| `--model MODEL` | Select `gpt-4o-transcribe-diarize` or non-diarizing `gpt-transcribe` | `gpt-4o-transcribe-diarize` |

| Model | Diarization | Intended use |
| --- | --- | --- |
| `gpt-4o-transcribe-diarize` | Yes | Speaker-aware transcription; Japanese is the primary validated use, and English has also been tested with real audio |
| `gpt-transcribe` | No | Multilingual original-language transcription |

With input at or below 25 MB, `--auto-split` retains the existing single-file path. With `--split-only` too, it exits without calling the API.

`--language` is an input-language hint, not an output-language lock. `gpt-transcribe` requires a separate Azure deployment configured as `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT` and does not provide speaker diarization.

Prompts are not used by default. `--prompt` / `--prompt-file` are optional experimental research features and do not guarantee improved accuracy.

## Next features

- [Speaker diarization and long audio](speaker-diarization.md): chunks, speaker IDs, and mapping
- [Speaker matching and identity-review assistance](speaker-matching.md): local-embedding suggestions
- [Installation and Azure configuration](installation.md): first-time setup
