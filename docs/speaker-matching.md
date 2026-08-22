# Speaker matching and identity-review assistance

## Purpose

Speaker matching assists review of speakers that received different IDs in different long-audio chunks, using local audio-embedding similarity. It neither verifies identity nor automatically infers a person's name. For important use cases, a person must make the final decision against the original audio.

## Optional dependency

This feature creates CPU embeddings with SpeechBrain ECAPA-TDNN. It is not needed for normal transcription. Install `ffmpeg` / `ffprobe` and the speaker-specific optional dependency.

```bash
pip install -r requirements-speakers.txt
```

`requirements-speakers.txt` collects optional dependencies solely for speaker matching. Audio samples are processed locally and are not sent to an additional external speaker-recognition API. Any network activity required by SpeechBrain itself, such as model retrieval, follows that dependency's behavior.

## Workflow

1. Export a speaker map from `*.merged.json` and append initial suggestions.

   ```bash
   python transcribe.py input.merged.json \
     --export-speakers \
     --suggest-speaker-matches
   ```

2. Open `input.speakers.txt` and enter a person's name only for speakers that a human can confidently identify from the audio.
3. Use those human-entered names as references to evaluate unassigned speakers.

   ```bash
   python transcribe.py input.merged.json \
     --annotate-speaker-matches input.speakers.txt
   ```

4. Review `# speaker-auto:`, name `# speaker-match:`, and peer-candidate `# speaker-match:` comments.
5. When appropriate, a person corrects or confirms names, then generates a named transcript with `--speaker-map`.

`--suggest-speaker-matches` is valid only with `--export-speakers`. Both matching modes require a `.merged.json`, its manifest beside it, and the chunk audio.

### Trying different thresholds

The speaker-matching defaults are an auto threshold of `0.75`, a suggestion threshold of `0.60`, and an auto margin of `0.10`. Normally there is no need to state them explicitly, but the default values can be passed when you want to confirm the settings as you run matching.

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.10
```

To make auto assignment more conservative, raise the auto threshold. Fewer names will be filled automatically, and only candidates with higher similarity are eligible. More speakers may therefore remain unassigned.

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.80 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.10
```

Keeping the auto threshold unchanged and increasing the margin requires a clearer difference between the first- and second-ranked names before auto assignment. Even with high similarity, a small gap between candidates makes automatic assignment less likely.

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.15
```

To show a broader set of candidates for human review, lower the suggestion threshold. Weaker suggestions may then appear as well. The suggestion threshold must remain lower than the auto threshold.

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.55 \
  --speaker-auto-margin 0.10
```

Lowering thresholds increases suggestions and auto assignments, but also increases the risk of an incorrect assignment. Raising the auto threshold or margin leaves more speakers safely unassigned. Similarity is not itself a probability of identity. The defaults are initially calibrated on real data, not universal optimum values for every meeting or recording environment. Start with the defaults in normal use; if changing values, compare them first on data with known correct answers. See [Limitations](#limitations) for more detail.

## Scoring and auto assignment

References are only speakers whose names were entered by a human and whose embeddings were created successfully. An auto-assigned name marked by the immediately preceding `# speaker-auto:` is never reused as a reference on a later run. This prevents unreviewed results from propagating without limit.

The CLI excludes references in the candidate's own chunk. For each name, it ranks cosine similarities to its references and uses the mean of the best two as that name's score. With only one reference, that similarity is the score. The recorded reference ID is the reference with that name's highest individual similarity.

Defaults are:

```text
Auto assignment threshold: 0.75
Suggestion threshold:      0.60
Auto margin:               0.10
```

Similarity alone does not trigger auto assignment. The best name must also lead the second-best name by the required margin. If there is only one ranked name, the second score is treated as `-1.0`.

```text
best score >= auto threshold
AND
best score - second score >= auto margin
```

When both conditions hold, the CLI fills an empty mapping and writes `# speaker-auto:` immediately above it. When auto assignment does not apply but the best score meets the suggestion threshold, it leaves the mapping empty and writes `# speaker-match:`. A candidate that was not auto-assigned can additionally receive a peer suggestion for an empty candidate in another chunk. Name and peer suggestions can both appear.

To promote an auto-assigned name to human-confirmed, remove its immediately preceding `# speaker-auto:` line, edit the name if necessary, and run matching again.

## Comparison samples

For each speaker, a segment of at least four seconds is a standalone sample. Segments shorter than four seconds are collected only within the same chunk and the same speaker; they become one sample when their total reaches at least six seconds. Insufficient leftovers are not used.

There are at most three samples and at most 20 seconds total per speaker. To combine short ranges, the CLI extracts each range separately and concatenates them, so it does not include another speaker's intervening audio. A speaker without chunk audio, a usable sample, or successful extraction/embedding is not forced into an identity decision.

## CLI option reference

| Option | Purpose | Default |
| --- | --- | --- |
| `--export-speakers` | Export a speaker-map template from raw JSON | Disabled |
| `--speaker-map SPEAKER_MAP` | Read a speaker map and create a named Markdown transcript | None |
| `--suggest-speaker-matches` | Append matching suggestions after exporting a map; requires `--export-speakers` | Disabled |
| `--annotate-speaker-matches ANNOTATE_SPEAKER_MATCHES` | Append matching suggestions to an existing speaker map | None |
| `--speaker-auto-threshold SPEAKER_AUTO_THRESHOLD` | Score threshold for auto-filled names; use with a matching mode | `0.75` |
| `--speaker-suggest-threshold SPEAKER_SUGGEST_THRESHOLD` | Score threshold for name and peer suggestions; use with a matching mode | `0.60` |
| `--speaker-auto-margin SPEAKER_AUTO_MARGIN` | Required difference between the first and second score for auto fill; use with a matching mode | `0.10` |

`--export-speakers`, `--speaker-map`, and `--annotate-speaker-matches` are mutually exclusive. Explicit thresholds and margin require a matching mode. The suggestion threshold must be lower than the auto threshold, and margin must be from `0.0` through `1.0`.

## Limitations

- Very short utterances and backchannels may not yield embeddings or a trustworthy comparison.
- A speaker split into fine diarization IDs may not be automatically assigned to a person.
- Thresholds are initial calibration values based on the current evaluation data; they are not universal constants guaranteed for every meeting or recording environment.
- Results can change with microphones, rooms, participant counts, and speaker composition.
- Leaving a speaker unassigned is a safe outcome, not an error.
- Similarity is not a probability that proves identity.

`evaluate_speaker_matching.py`, which normal transcription does not call, is an offline research and calibration utility that reuses the production sample selection and embedding extraction. It requires explicit `--cache`, `--json`, and `--csv` output paths.

See [speaker diarization and long audio](speaker-diarization.md) or [basic usage](basic-usage.md) next.
