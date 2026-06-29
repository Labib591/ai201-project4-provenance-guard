"""Signal 2 — Stylometric heuristics (pure Python). Structural.

Measures content-independent distributional properties of the text and maps them
to an ai_likelihood in [0,1] (1 = reads as AI). Three sub-metrics (planning.md §1):

  burstiness  (0.55) : sentence-length coefficient of variation. Humans write
                       bursty prose (mix of short and long sentences); AI is more
                       uniform. Low CV -> AI.
  punctuation (0.30) : density of expressive punctuation (- ; : ! ? ( ) ... ').
                       Humans punctuate irregularly; AI is clean. Low density -> AI.
  ttr         (0.15) : type-token ratio over a 100-word window. Polished AI prose
                       avoids repetition (higher TTR). Centered so typical prose is
                       ~neutral and a gentle slope keeps it from ever dominating.

Unreliable on short text (< ~40 words); the scorer's short-text gate drops this
signal's weight there. Penalizes legitimately uniform human writing (formal/ESL) —
a documented blind spot that the asymmetric thresholds + appeals path exist for.
"""
import re
from statistics import mean, pstdev

_SENT_SPLIT = re.compile(r"[.!?]+")
_WORD = re.compile(r"[A-Za-z']+")
_EXPRESSIVE = "—–;:!?()\"…'"  # em/en dash, ; : ! ? ( ) " ... '

SUB_WEIGHTS = {"burstiness": 0.55, "punctuation": 0.30, "ttr": 0.15}


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _sentences(text):
    return [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]


def _words(text):
    return _WORD.findall(text.lower())


def _burstiness_ai(sentences):
    lengths = [len(_WORD.findall(s)) for s in sentences]
    lengths = [n for n in lengths if n > 0]
    if len(lengths) < 2 or mean(lengths) == 0:
        return 0.5  # unmeasurable -> neutral
    cv = pstdev(lengths) / mean(lengths)
    # cv <= 0.25 (uniform) -> 1.0 AI ; cv >= 0.70 (bursty) -> 0.0 human
    return _clamp((0.70 - cv) / (0.70 - 0.25))


def _punctuation_ai(text, word_count):
    if word_count == 0:
        return 0.5
    expressive = sum(text.count(ch) for ch in _EXPRESSIVE)
    density = expressive / word_count
    # density <= 0.01 (clean) -> 1.0 AI ; >= 0.08 (expressive) -> 0.0 human
    return _clamp((0.08 - density) / (0.08 - 0.01))


_TTR_MIN_TOKENS = 60  # below this, raw TTR saturates (short text rarely repeats)


def _ttr_ai(words):
    window = words[:100]
    if len(window) < _TTR_MIN_TOKENS:
        return 0.5  # not enough tokens for TTR to be meaningful -> neutral
    ttr = len(set(window)) / len(window)
    # ttr 0.55 -> 0.0 ; 0.85 -> 1.0 ; ~0.70 ~ neutral
    return _clamp((ttr - 0.55) / (0.85 - 0.55))


def stylometry_signal(text):
    """Return {'ai_likelihood': float, 'metrics': {...}} for the given text."""
    sentences = _sentences(text)
    words = _words(text)
    wc = len(words)

    burst = _burstiness_ai(sentences)
    punct = _punctuation_ai(text, wc)
    ttr = _ttr_ai(words)

    score = (
        SUB_WEIGHTS["burstiness"] * burst
        + SUB_WEIGHTS["punctuation"] * punct
        + SUB_WEIGHTS["ttr"] * ttr
    )
    return {
        "ai_likelihood": round(_clamp(score), 3),
        "metrics": {
            "word_count": wc,
            "sentence_count": len(sentences),
            "burstiness_ai": round(burst, 3),
            "punctuation_ai": round(punct, 3),
            "ttr_ai": round(ttr, 3),
        },
    }
