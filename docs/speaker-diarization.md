# Speaker diarization and long audio

## What diarization means

Speaker diarization attaches the speaker IDs returned by Azure to transcript segments. It does not identify a person by real name. To add names, a person reviews a speaker map and may use [speaker matching](speaker-matching.md) as assistance.

Very short backchannels such as “yes” or “uh-huh” can be split into separate speaker IDs or lack enough acoustic information for reliable speaker matching.

## Speaker mapping

Export a map template from single-file raw JSON.

```bash
python transcribe.py meeting.raw.json --export-speakers
```

A person reviews and edits `meeting.speakers.txt`, then generates a separate named Markdown transcript.

```bash
python transcribe.py meeting.raw.json --speaker-map meeting.speakers.txt
```

The `*.raw.json` and original `*.transcript.md` remain unchanged; the CLI writes `*.transcript.named.md`. IDs with empty names remain speaker IDs.

## Long audio over 25 MB

The Azure API's 25 MB per-request limit remains in effect. With explicit `--auto-split`, the CLI creates local chunks, posts them sequentially, and merges the results.

```bash
python transcribe.py meeting.m4a --auto-split
```

The default target is 20 MB per chunk and the absolute limit is 25 MB. The CLI derives a duration from effective bytes/second, clamps it to 60–1800 seconds, and uses `ffmpeg -f segment -c copy`. It checks actual sizes before upload and does not automatically re-encode. Use `--target-size-mb 18` to adjust the target; `--split-only` only splits and creates a manifest, without an API request.

```text
meeting.manifest.json
meeting.chunks/meeting.c001.m4a
meeting.chunks/meeting.c001.raw.json
meeting.merged.json
meeting.transcript.md
```

The manifest keeps hashes, offsets, status, attempt history, and the actual `--language` and `--model` values; verified completed chunks are reused on a later run. Resume stops with an error if the requested language or model differs from the manifest, so rerun with the same settings or a different output directory. Chunk audio and chunk raw JSON are not removed automatically. A chunk that was `in_progress` when interrupted is posted again, so at most one chunk can be billed twice.

### Observed cost estimate

As of August 21, 2026, Azure Cost Analysis showed approximately JPY 229 accumulated after transcribing about 2 h 7 min 32 s of meeting audio with diarization. About two minutes of short tests had run beforehand, so most of the amount is expected to come from the long run, but it is not an exact single-job price. A simple conversion is approximately JPY 108 per audio hour; a rough observed estimate at that date is JPY 100–110 per audio hour. Actual charges vary with Azure pricing, exchange rates, region, deployment, model availability, and billing conditions. Check Azure Portal Cost Analysis for actual charges.

## Chunks and speaker IDs

In `*.merged.json`, speaker IDs are namespaced by chunk. For example, `c001-A` means the speaker Azure labeled `A` inside chunk `c001`. The same person may get a different ID in another chunk, and the same `A` across chunks is not assumed to be one person.

Export a map from merged JSON for long audio.

```bash
python transcribe.py meeting.merged.json --export-speakers
```

Then enter names after human review, or continue to [speaker matching and identity-review assistance](speaker-matching.md).

## Additional limitations

The CLI does not independently validate supported audio formats or convert audio; it posts the specified file to the Azure API. For audio over 25 MB without `--auto-split`, it stops without calling the API. Overlap or silence-boundary splitting, automatic re-encoding fallback, parallel chunk requests, automatic retry, and automatic chunk cleanup are not current features.
