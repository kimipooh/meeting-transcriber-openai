# Meeting Transcriber with OpenAI

[日本語](README-ja.md)

This Python CLI transcribes Japanese meeting audio with speaker diarization through `gpt-4o-transcribe-diarize` on Microsoft Azure / Microsoft Foundry.

It can use Azure Pay-As-You-Go billing, so operation can be charged according to usage. Depending on the Azure agreement, charges are invoiced monthly, allowing use without making a prepaid-credit model mandatory.

It preserves Azure responses as raw JSON and produces the normal transcript, speaker map, and named transcript as separate derivatives that never overwrite one another.

## Key features

- Japanese transcription and speaker diarization through the Azure API
- Preserved raw JSON and Markdown transcripts
- Explicit chunk splitting, resume, and merging for audio over 25 MB
- Human-reviewed speaker maps and named Markdown transcripts
- Optional local-embedding assistance for cross-chunk speaker matching

## Requirements

- Python 3.11 or later
- An Azure / Microsoft Foundry deployment of `gpt-4o-transcribe-diarize`, endpoint, and API key
- `ffmpeg` / `ffprobe` when using `--auto-split` for audio over 25 MB or speaker matching

## Quick Start

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY`, and `AZURE_FOUNDRY_DEPLOYMENT` in `.env`, then provide an audio file.

```bash
python transcribe.py meeting.m4a
```

By default, `meeting.raw.json` and `meeting.transcript.md` are created in the current working directory.

Create a human-reviewable mapping from raw JSON (or merged JSON for long audio).

```bash
python transcribe.py meeting.raw.json --export-speakers
```

For optional cross-chunk matching suggestions, install the optional dependency and run it from merged JSON.

```bash
pip install -r requirements-speakers.txt
python transcribe.py meeting.merged.json --export-speakers --suggest-speaker-matches
```

## Documentation

- [Installation and Azure configuration](docs/installation.md)
- [Basic usage](docs/basic-usage.md)
- [Speaker diarization and long audio](docs/speaker-diarization.md)
- [Speaker matching and identity-review assistance](docs/speaker-matching.md)
- [Development](docs/development.md)
- [Detailed first-time Azure setup](docs/setup/azure-setup.md)

## Privacy / Security

Never commit API keys, a `.env` containing real values, or the real resource name in an endpoint. Keep credentials only in a local `.env`. Speaker matching creates audio embeddings locally and does not send audio to an additional external speaker-recognition API. Check important transcription and name mappings against the original audio.

## Copyright

Copyright © 2026 Kimiya Kitani

## License

See [LICENSE](LICENSE).
