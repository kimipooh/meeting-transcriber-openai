# Transcription language detection experiment (2026-09-10)

## Purpose

This experiment examined how Azure OpenAI transcription handles an unsupported explicit language code, omitted language parameters, and prompt guidance. It also checked whether script choice and automatic language detection were sufficient evidence for research-quality transcription.

The tests used Azure OpenAI API version `2025-04-01-preview` and the `gpt-transcribe` model. Audio, full transcripts, raw JSON responses, credentials, and environment-specific endpoint or deployment values are not included in this record.

## Request conditions and results

| Audio | Request condition | API result | Technical observation | Evaluation |
| --- | --- | --- | --- | --- |
| Recording A, approximately 6 minutes | `language=lo` | HTTP 400 | No transcript was returned. | Unavailable with the tested Azure API. |
| Recording A | `languages[]=lo` | HTTP 400 | No transcript was returned. | The tested candidate-array form was unavailable with Azure `2025-04-01-preview`. |
| Recording A | No language parameter | HTTP 200 | The output contained 1,369 Thai characters. | The language was misidentified; unusable for the intended Lao transcription. |
| Recording A | No language parameter plus a prompt identifying the audio as Lao and requesting Lao script | HTTP 200 | The output contained 726 Lao characters. | The text was not meaningful and was rejected for research use. |
| Recording B, 575 seconds | No language parameter plus the same incorrect Lao prompt | HTTP 200 | The response reported `vi`, and the 5,084-character output formed a broadly coherent Vietnamese interview. | Candidate for Vietnamese research use, not Lao ASR evaluation. Expert comparison with the original audio is still required. |

For Recording B, the detected language was represented in the response as:

```json
{
  "languages": [
    {
      "code": "vi"
    }
  ]
}
```

No interview text or identifying biographical details are reproduced here.

## Findings

- Azure OpenAI `2025-04-01-preview` rejected both the explicit `language=lo` request and the tested `languages[]=lo` form.
- Omitting language parameters enabled automatic detection, but Recording A was misidentified as Thai.
- The Lao prompt caused Lao-script output for Recording A, but the content was meaningless. Producing the requested script is not evidence that transcription succeeded.
- For Recording B, automatic detection returned `vi` and the audio evidence took precedence over the incorrect Lao prompt. The resulting Vietnamese content was internally coherent enough to be a candidate for further review.
- Recording B must not be used as Lao ASR evaluation material.
- A prompt is auxiliary context, not a guarantee that the API will force a language or produce accurate content.
- Apparent recognition errors and repetitions remain. Before research use, a researcher who understands Vietnamese must compare the transcript with the original audio.
- Content accuracy must be evaluated by a researcher who understands the target language; character-set or script checks alone are insufficient.

## API-use limit

The investigation limited new API submissions to three requests: the `languages[]=lo` attempt, the automatic-detection attempt for Recording A, and the Lao-prompt attempt for Recording A. The earlier `language=lo` failure and the Recording B result were evaluated from existing artifacts rather than repeated.
