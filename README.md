# Meeting Transcriber with OpenAI

## Overview

This Python CLI transcribes Japanese meeting audio with speaker diarization using `gpt-4o-transcribe-diarize` deployed on Microsoft Azure / Microsoft Foundry. Using Microsoft Azure or Microsoft Foundry enables postpaid billing. It preserves Azure responses as raw JSON and creates Markdown with speaker IDs and timestamps. Human-reviewed speaker maps can produce a separate named transcript without modifying the raw response or original transcript.

Files larger than 25 MB can be processed only when `--auto-split` is explicitly selected. The CLI then keeps the audio chunks and each chunk's immutable raw response, tracks progress in a manifest, resumes from verified completed chunks, and creates a separate merged JSON result.

## Requirements

- Python 3.11 or later
- `requests`
- `python-dotenv`
- `ffmpeg` and `ffprobe` only when using `--auto-split` for input over 25 MB

## Setup

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set these values in `.env`. Never commit real values.

```text
AZURE_FOUNDRY_ENDPOINT=
AZURE_FOUNDRY_API_KEY=
AZURE_FOUNDRY_DEPLOYMENT=
```

The endpoint must use the form `https://<resource-host>` without a path or query.

For first-time Azure setup, see:
[docs/setup/azure-setup.md](docs/setup/azure-setup.md)

## Normal transcription

For an input of 25 MB or less:

```bash
python transcribe.py meeting.m4a
```

The default output directory is the current working directory, including when the script is invoked through a symlink. Use `--output-dir` to select another directory.

```text
meeting.raw.json
meeting.transcript.md
```

The request retains the verified API parameters: model `gpt-4o-transcribe-diarize`, language `ja`, response format `diarized_json`, and `chunking_strategy=auto`.

## Long audio over 25 MB

The Azure API's 25 MB per-request limit still applies. This CLI handles a larger source file by splitting it locally and sending each resulting chunk as a separate request; it does not remove or change that API limit.

Automatic splitting is opt-in:

```bash
python transcribe.py meeting.m4a --auto-split
```

The default target is 20 MB per chunk while 25 MB remains the absolute maximum. The CLI calculates a time length from the effective bytes per second, clamps that length to 60–1800 seconds (a 30-minute maximum, not a fixed duration), and uses `ffmpeg -f segment -c copy`. It verifies actual output sizes before making any API request and does not automatically fall back to re-encoding.

The target can be adjusted only with `--auto-split`:

```bash
python transcribe.py meeting.m4a --auto-split --target-size-mb 18
```

To split and create the manifest without any HTTP request:

```bash
python transcribe.py meeting.m4a --auto-split --split-only
```

If `--auto-split` is used with a file of 25 MB or less, the CLI reports that splitting is unnecessary and uses the existing single-file path. With `--split-only`, it reports that no split is needed and exits without an API request.

### Long-audio outputs

```text
meeting.manifest.json
meeting.chunks/
  meeting.c001.m4a
  meeting.c001.raw.json
  meeting.c002.m4a
  meeting.c002.raw.json
  ...
meeting.merged.json
meeting.transcript.md
```

The manifest records source and chunk SHA-256 values, measured durations, offsets, status, attempts, timestamps, and relative artifact paths. It is saved atomically through a temporary file and `os.replace()`. It never records the endpoint, deployment name, or API key.

Re-running the same command automatically resumes. A chunk is reused only when it is `done`, both its audio and parseable raw JSON exist, its audio hash matches, and the source hash still matches. Chunks are posted sequentially and processing fails fast on the first error. There is no automatic retry.

If execution ends while a chunk is `in_progress`, that chunk is sent again because no local result is available. If Azure already processed it, up to one chunk may be billed twice.

Chunk audio and chunk raw JSON are not deleted automatically. The merged JSON is a new derivative: it leaves all chunk raw responses unchanged, adjusts timestamps with each measured chunk offset, and namespaces speakers as `c001-A`, `c002-A`, and so on. Identical labels in different chunks are never assumed to identify the same person. Markdown includes explicit chunk-boundary comments.

### Observed cost estimate

As of August 21, 2026, Azure Cost Analysis showed an accumulated cost of approximately JPY 229 after processing a meeting recording of about 2 h 7 min 32 s with `gpt-4o-transcribe-diarize`. Only about two minutes of short testing had been performed beforehand, so most of the accumulated amount is expected to come from the long-audio transcription; however, this should not be treated as an exact single-job charge or an official Azure price. A simple conversion gives approximately JPY 108 per audio hour. For rough budgeting, around JPY 100–110 per audio hour is a reasonable observed estimate for this environment as of August 21, 2026. Actual charges may vary with Azure pricing, exchange rates, region, deployment type, model availability, and billing conditions. Verify actual charges in Azure Cost Analysis.

## Output

```text
meeting.raw.json
meeting.transcript.md
```

- `meeting.raw.json`: the raw Azure API response. It is the source of truth for reprocessing and verification.
- `meeting.transcript.md`: uses Azure's speaker IDs and segment start times when diarized segments are present; for responses without segments, it notes that and includes whatever text was returned.

## Speaker mapping

Export a speaker-map template from a single raw response:

```bash
python transcribe.py meeting.raw.json --export-speakers
```

For long audio, use the merged JSON:

```bash
python transcribe.py meeting.merged.json --export-speakers
```

The long-audio map includes chunk time ranges and namespaced IDs:

```text
# Speaker mapping
# c001 = 00:00:00 - 00:11:26
c001-A=Alice
c001-B=Bob
# c002 = 00:11:26 - 00:22:52
c002-A=Bob
c002-B=Alice
```

Assign the same display name to IDs that a human has confirmed belong to the same person. They then appear under the same real name in the named Markdown; the CLI does not infer that identity automatically.

```bash
python transcribe.py meeting.merged.json \
  --speaker-map meeting.speakers.txt
```

This creates `meeting.transcript.named.md` without changing the merged JSON or original transcript.

## Limitations

- No voiceprint or LLM-based cross-chunk speaker identification
- No overlap or silence-boundary splitting
- No automatic re-encoding
- No parallel API requests
- No automatic retry or exponential backoff
- No GUI, meeting-minutes generation, summaries, database, or cloud-storage integration
- No automatic chunk cleanup or `--redo-chunks` / `--cleanup-chunks`

Transcription and diarization may be inaccurate. Verify important content against the original audio.

## Development

Run the test suite before submitting changes:

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

See `AGENTS.md` for the project's development conventions (architecture invariants, encoding rules, and scope discipline).

## Security

Never commit real Azure credentials. Keep `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY`, and `AZURE_FOUNDRY_DEPLOYMENT` only in your local `.env` (excluded via `.gitignore`); use `.env.example` as the template. The CLI does not log or print credential values.
