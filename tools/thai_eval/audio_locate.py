"""Optional decoded-envelope locator; decoded samples determine duration."""

import subprocess


class AudioLocateUnavailable(Exception):
    pass


def _decode_samples(path, sample_rate):
    try:
        import numpy as np
    except ImportError:
        raise AudioLocateUnavailable("audio decoding requires optional numpy")
    try:
        output = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "s16le",
                "-",
            ],
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        raise AudioLocateUnavailable("audio decoding requires ffmpeg on PATH")
    except subprocess.CalledProcessError as error:
        raise AudioLocateUnavailable("ffmpeg could not decode audio: %s" % error)
    return np.frombuffer(output, dtype="<i2").astype(float)


def decoded_duration_seconds(path, sample_rate=1000):
    """Return duration from decoded PCM samples, never container metadata."""
    return len(_decode_samples(path, sample_rate)) / float(sample_rate)


def locate_clip(clip_path, parent_path, envelope_hz=10, sample_rate=1000):
    try:
        import numpy as np
    except ImportError:
        raise AudioLocateUnavailable("locate-clip requires optional numpy")

    frame = sample_rate // envelope_hz

    def envelope(path):
        samples = _decode_samples(path, sample_rate)
        samples = samples[: len(samples) // frame * frame]
        if not len(samples):
            raise AudioLocateUnavailable("decoded audio is too short")
        values = np.abs(samples).reshape(-1, frame).mean(axis=1)
        return (values - values.mean()) / (values.std() or 1.0)

    clip = envelope(clip_path)
    parent = envelope(parent_path)
    if len(clip) > len(parent):
        raise AudioLocateUnavailable("clip is longer than parent")
    scores = np.correlate(parent, clip, mode="valid") / len(clip)
    order = np.argsort(scores)[-5:][::-1]
    return {
        "offset_seconds": float(order[0]) / envelope_hz,
        "score": float(scores[order[0]]),
        "method": "envelope-xcorr",
        "envelope_hz": envelope_hz,
        "top": [[float(index) / envelope_hz, float(scores[index])] for index in order],
    }
