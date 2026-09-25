from __future__ import annotations

import unittest
from unittest import mock

import transcribe


class HttpDurationErrorTests(unittest.TestCase):
    def test_duration_limit_400_has_split_guidance_and_redacts_values(self):
        response = mock.Mock(status_code=400)
        response.json.return_value = {"error": {"message": (
            "Audio Duration 1800.0 seconds is Longer Than 1500 seconds "
            "which is the Maximum for this model; test-key https://example.test deploy-test"
        )}}
        with self.assertRaises(transcribe.TranscriptionError) as caught:
            transcribe.raise_for_http_error(response, "test-key",
                                            "https://example.test", "deploy-test")
        message = str(caught.exception)
        self.assertIn("--auto-split", message)
        self.assertIn("ffprobe", message)
        self.assertNotIn("endpoint形式", message)
        self.assertNotIn("test-key", message)
        self.assertNotIn("deploy-test", message)

    def test_other_400_keeps_existing_guidance(self):
        response = mock.Mock(status_code=400)
        response.json.return_value = {"error": {"message": "invalid request"}}
        with self.assertRaisesRegex(transcribe.TranscriptionError,
                                    "endpoint形式、api-version、deployment設定"):
            transcribe.raise_for_http_error(response, "key", "https://example.test")

    def test_top_level_detail_is_recognized(self):
        response = mock.Mock(status_code=400)
        response.json.return_value = {"detail": "audio duration 1800 is longer than maximum 1500"}
        with self.assertRaisesRegex(transcribe.TranscriptionError, "--auto-split"):
            transcribe.raise_for_http_error(response, "key", "https://example.test")


if __name__ == "__main__":
    unittest.main()
