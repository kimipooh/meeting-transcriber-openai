# Development

For implementation changes, run at least:

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

Live API tests incur cost and send data externally, so do not run them without explicit authorization. Keep mock results distinct from real API results.

Raw JSON, chunk raw JSON, the original transcript Markdown, speaker maps, and named transcripts are derivatives with separate roles. Post-processing never overwrites raw JSON or the original transcript. `AGENTS.md` is the authoritative source for detailed invariants, security, Markdown BOM rules, and scope discipline.

Speaker-matching research and calibration are isolated from normal transcription in `evaluate_speaker_matching.py`. Keep research data in `docs/research/` and `docs/research/tested/`; do not copy real meeting content, names, audio paths, or ground truth into public documentation.
