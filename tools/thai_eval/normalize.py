"""Thai text normalization for evaluation.

Evaluation removes whitespace because Thai word spacing is arbitrary in both
research transcripts and ASR output; retaining it would inflate CER without
linguistic meaning.
"""

import re
import unicodedata

NORMALIZATION_VERSION = "thai-norm/1"
_INVISIBLE = "\ufeff\u200b\u200c\u200d\u00ad"
_SPACES = "\u00a0\u3000\u2002\u2003\u2009\u202f\t\r\n"
_FULLWIDTH = str.maketrans({chr(i): chr(i - 0xFEE0) for i in range(0xFF01, 0xFF5F)})
_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
_PUNCT = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~“”‘’«»…–—・、。「」（）／"


def normalize_text(text, mode="evaluation"):
    if mode not in ("strict", "evaluation"):
        raise ValueError("mode must be 'strict' or 'evaluation'")
    result = unicodedata.normalize("NFC", text)
    result = result.translate({ord(c): None for c in _INVISIBLE})
    result = result.translate({ord(c): " " for c in _SPACES})
    result = result.translate(_FULLWIDTH)
    result = re.sub(" +", " ", result).strip()
    if mode == "strict":
        return result
    result = result.lower().translate(_THAI_DIGITS)
    result = result.translate({ord(c): None for c in _PUNCT})
    return re.sub(r"\s+", "", result)


def normalization_report(mode="evaluation"):
    normalize_text("", mode)
    steps = [
        "Unicode NFC",
        "remove invisible characters",
        "map spaces",
        "full-width ASCII to half-width",
        "collapse spaces",
    ]
    if mode == "evaluation":
        steps += [
            "lowercase",
            "Thai digits to ASCII",
            "remove punctuation",
            "remove whitespace",
        ]
    return {"version": NORMALIZATION_VERSION, "mode": mode, "steps": steps}
