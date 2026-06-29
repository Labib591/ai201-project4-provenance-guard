"""Signal 3 — AI-phrase / cliche detector (pure Python). Lexical. [ensemble stretch]

Counts lexical "tells" over-represented in LLM output and scales an ai_likelihood
with their density per 100 words. This is lexical fingerprinting — orthogonal to
the LLM's gestalt (Signal 1) and to the distribution statistics (Signal 2): a
passage can be statistically bursty yet riddled with cliches, or vice versa.

Blind spot: trivially evaded by editing the phrases out, and can lightly
false-positive on formal essay writing. It carries the smallest ensemble weight
(0.15) precisely because it is the easiest to game.
"""
import re

# Curated to avoid nested double-counting (no bare "delve" alongside "delve into",
# no "rich tapestry" alongside "tapestry"). Generic corporate single words
# (robust/leverage/seamless/holistic) are intentionally excluded to limit false
# positives on legitimate formal human writing.
_AI_PHRASES = [
    "important to note",   # also matches "it's/it is important to note"
    "worth noting",        # also matches "it's/it is worth noting"
    "in conclusion", "in summary", "furthermore", "moreover", "additionally",
    "delve into", "navigate the complexities", "navigating the complexities",
    "a testament to", "crucial role", "vital role", "in today's",
    "in the realm of", "when it comes to", "at the end of the day",
    "a wide range of", "essential to",  # also matches "it is/it's essential to"
    "paradigm shift", "transformative", "ever-evolving", "ever-changing",
    "cutting-edge", "game-changer", "unlock the potential", "harness the power",
    "tapestry",
]

_WORD = re.compile(r"[A-Za-z']+")
BASE = 0.15        # absence of tells is only weak evidence of human authorship
PER_MATCH = 0.20   # AI-ness added per match-per-100-words
CAP = 0.95


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def phrase_signal(text):
    """Return {'ai_likelihood': float, 'matched_phrases': [...], ...}."""
    low = text.lower()
    word_count = len(_WORD.findall(low))

    matched = []
    total = 0
    for phrase in _AI_PHRASES:
        count = low.count(phrase)
        if count:
            matched.append(phrase)
            total += count

    per_100 = (total / word_count * 100) if word_count else 0.0
    score = _clamp(BASE + PER_MATCH * per_100, 0.0, CAP)
    return {
        "ai_likelihood": round(score, 3),
        "matched_phrases": matched,
        "matches_per_100_words": round(per_100, 2),
    }
