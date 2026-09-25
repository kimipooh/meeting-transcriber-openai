# Meeting Transcriber with OpenAI

[日本語](README-ja.md)

This Python CLI transcribes meeting audio. It preserves the API response as JSON files and generates the normal transcript, speaker map, and named transcript as separate derivatives that do not overwrite one another.

This tool has been verified with the OpenAI API available through Microsoft Azure / Microsoft Foundry on a Pay-As-You-Go basis. Depending on the contract, Azure usage may be billed monthly, which can be useful for operation at universities and similar institutions without requiring a prepaid-credit model.

Azure is one environment where this tool has been verified; it is not inherently required for speech transcription itself.

## Why two models

This tool was originally developed for diarized transcription of Japanese meeting audio. As its use expanded to English meetings and multilingual interviews, preserving transcription in the original language became important alongside speaker diarization. It therefore supports `gpt-4o-transcribe-diarize` and `gpt-transcribe` for different purposes.

`gpt-4o-transcribe-diarize` is for meetings and interviews that need speaker diarization. Japanese is its primary validated target, and English has also been verified with real meeting audio. In contrast, `gpt-transcribe` does not perform speaker diarization, but is used when preserving multilingual audio in its original language matters more.

Quality is not guaranteed to be uniform across all languages, so check representative real audio before research use.

| Model | Diarization | Primary use |
| --- | --- | --- |
| `gpt-4o-transcribe-diarize` | Yes | Speaker-distinguished meetings and interviews |
| `gpt-transcribe` | No | Multilingual original-language transcription |

Set the input-language hint with `--language` (default: `ja`). It does not fix the output language. The implementation accepts lowercase two-letter ISO 639-1 language codes. With `gpt-transcribe`, `--auto-detect-language` omits `language`, `languages`, and `languages[]` from the API request. `--prompt` or `--prompt-file` can add optional context, but a prompt is only guidance and does not guarantee the detected language or transcription accuracy.

## Key features

- Selectable transcription models: diarizing default `gpt-4o-transcribe-diarize` or non-diarizing `gpt-transcribe`
- Preserves the unmodified API response as JSON and produces Markdown transcript files
- Explicit chunk splitting, resume, and merging for audio over 25 MB
- Human-reviewed speaker maps and named Markdown transcript files
- Optional local-embedding assistance for cross-chunk speaker matching

## Requirements

- Python 3.11 or later
- Azure / Microsoft Foundry deployments, endpoint, and API key
- `ffmpeg` / `ffprobe` when using `--auto-split` for audio over 25 MB, diarized audio over 1200 seconds, or speaker matching

## Quick Start

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set the connection values in `.env`. `AZURE_FOUNDRY_DEPLOYMENT` is retained for backward compatibility as the default `gpt-4o-transcribe-diarize` deployment. To use `gpt-transcribe`, provision a separate deployment and set `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT`.

```dotenv
AZURE_FOUNDRY_ENDPOINT=...
AZURE_FOUNDRY_API_KEY=...
AZURE_FOUNDRY_DEPLOYMENT=...
AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT=...
```

```bash
python transcribe.py meeting.m4a
```

By default, output is created in the current working directory. For multilingual original-language transcription without speaker diarization, select a separately deployed `gpt-transcribe` model; the Thai language code below only illustrates the option:

```bash
python transcribe.py meeting.m4a --language th --model gpt-transcribe
```

To let `gpt-transcribe` detect the language without sending a language parameter, use:

```bash
python transcribe.py meeting.m4a \
  --model gpt-transcribe \
  --auto-detect-language \
  --prompt "Optional context for the transcription"
```

In the September 10, 2026 experiment, Azure OpenAI `2025-04-01-preview` rejected both `language=lo` and the tested `languages[]=lo` form. Automatic detection misidentified one recording as Thai. A Lao prompt made the output use Lao script, but the content was not meaningful and was rejected for research use. For a separate Vietnamese recording, automatic detection returned `vi` and produced a coherent Vietnamese interview despite the incorrect Lao prompt; it remains a candidate for use only after a Vietnamese-language researcher compares it with the original audio. Script choice alone is not evidence of a successful transcription. See the [anonymized language-detection experiment record](docs/experiments/transcription-language-detection-20260910.md).

Create a human-reviewable mapping from the JSON file preserving the original API response (or the merged JSON file for long audio).

```bash
python transcribe.py meeting.raw.json --export-speakers
```

For optional cross-chunk matching suggestions, install the optional dependency and run it from the merged JSON file.

```bash
pip install -r requirements-speakers.txt
python transcribe.py meeting.merged.json --export-speakers --suggest-speaker-matches
```

## Output files

For normal audio processing, the following files are created in the default output directory:

- `*.raw.json`: an unmodified JSON file containing the API response, used for post-processing and rechecking.
- `*.transcript.md`: the normal Markdown transcript file.
- `*.meta.json`: a JSON file produced for single-file processing that records the input, API settings, and output file names.

For long audio processed with `--auto-split`, the tool also creates `*.chunks/` containing chunk-level API responses, `*.manifest.json` recording processing history, and the merged `*.merged.json`. It does not overwrite the original API response or normal transcript: speaker maps are created as `*.speakers.txt`, and named results as `*.transcript.named.md`.

## Documentation

- [Installation and Azure configuration](docs/installation.md)
- [Basic usage](docs/basic-usage.md)
- [Speaker diarization and long audio](docs/speaker-diarization.md)
- [Speaker matching and identity-review assistance](docs/speaker-matching.md)
- [Development](docs/development.md)
- [Detailed first-time Azure setup](docs/setup/azure-setup.md)

## Privacy / Security

Do not publish API keys, `.env` files containing real values, real endpoint resource names, or other deployment-specific secrets. Before publishing repository contents, verify that no credentials or environment-specific secrets are included. Audio and transcripts can contain personal information or sensitive research material, so manage their storage, sharing, and publication scope appropriately.

Speaker matching creates audio embeddings locally and does not send audio to an additional external speaker-recognition API. Check important transcription and name mappings against the original audio.

## Copyright

Copyright © 2026 Kimiya Kitani

## License

See [LICENSE](LICENSE).
