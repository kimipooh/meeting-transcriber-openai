# Installation and Azure configuration

## Requirements

- Python 3.11 or later
- `requests` and `python-dotenv` (installed from `requirements.txt`)
- An Azure / Microsoft Foundry environment, a `gpt-4o-transcribe-diarize` deployment, endpoint, API key, and deployment name
- `ffmpeg` and `ffprobe` only for `--auto-split` on audio over 25 MB or speaker matching

## Python environment

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Place `.env` beside the real `transcribe.py`. When invoked through a symlink, the CLI still reads the `.env` beside the target script.

## Azure credentials

Set these three values in `.env`; never place real values under Git control.

```text
AZURE_FOUNDRY_ENDPOINT=
AZURE_FOUNDRY_API_KEY=
AZURE_FOUNDRY_DEPLOYMENT=
```

Use the form `https://<resource-host>` for the endpoint, without a path or query. For first-time Azure setup, see the [detailed Azure setup guide](setup/azure-setup.md).

By default, the CLI uses API-key authentication and sends `gpt-4o-transcribe-diarize`, `language=ja`, `response_format=diarized_json`, and `chunking_strategy=auto`; `chunking_strategy=auto` was required by the verified API behavior. With `--model gpt-transcribe`, it sends a plain JSON request without diarization-specific parameters, and `--language` selects the input-language hint.

## Next

Continue with [basic usage](basic-usage.md), [speaker diarization](speaker-diarization.md), or [speaker matching](speaker-matching.md).
