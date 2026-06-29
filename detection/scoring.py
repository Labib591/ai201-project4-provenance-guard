"""Confidence scoring — see planning.md §2.

Two numbers, deliberately separate:
  - ai_likelihood in [0,1] : direction/magnitude of AI-ness (drives the verdict)
  - confidence    in [0,1] : certainty of the verdict = 2*|ai_likelihood - 0.5|
                             (1.0 at the extremes, 0.0 at dead-center 0.5)

Asymmetric, human-protective thresholds — it takes strong evidence (>= 0.70) to
accuse content of being AI, but only <= 0.35 to call it human; everything between
is "uncertain". A false positive (labeling a human's work AI) is the worst outcome.

Milestone 3 uses verdict()/confidence() on the single LLM score. Milestone 4 adds
combine() to fuse all three signals via the weighted ensemble vote.
"""

# Asymmetric, human-protective. likely_ai requires >= 0.75 (i.e. >= 50% verdict
# confidence) because falsely accusing a human is the worst outcome; likely_human
# only needs <= 0.35. Everything between is "uncertain".
AI_THRESHOLD = 0.75
HUMAN_THRESHOLD = 0.35

# Ensemble weights (planning.md §1). LLM dominates but can never decide alone.
WEIGHTS = {"llm": 0.55, "stylometry": 0.30, "phrase": 0.15}

# Short-text gate: under this many words, stylometry is statistical noise, so its
# weight is redistributed to the LLM and the reported confidence is capped.
SHORT_TEXT_WORDS = 40
SHORT_TEXT_WEIGHTS = {"llm": 0.85, "stylometry": 0.0, "phrase": 0.15}
SHORT_TEXT_CONF_CAP = 0.5


def verdict(ai_likelihood):
    """Map a combined ai_likelihood to a 3-way attribution string."""
    if ai_likelihood >= AI_THRESHOLD:
        return "likely_ai"
    if ai_likelihood <= HUMAN_THRESHOLD:
        return "likely_human"
    return "uncertain"


def confidence(ai_likelihood):
    """Certainty of the verdict: high near 0/1, zero at the 0.5 midpoint."""
    return round(2 * abs(ai_likelihood - 0.5), 3)


def combine(llm_score, stylometry_score, phrase_score, word_count):
    """Fuse the three signal scores into one verdict via the weighted ensemble.

    Returns a dict with the combined ai_likelihood, the 3-way attribution, the
    verdict confidence, the weights actually used, and whether the short-text
    gate fired. When signals disagree the weighted mean lands near 0.5 -> the
    'uncertain' band, which is the safe outcome.
    """
    if word_count < SHORT_TEXT_WORDS:
        weights = dict(SHORT_TEXT_WEIGHTS)
        short = True
    else:
        weights = dict(WEIGHTS)
        short = False

    ai = (
        weights["llm"] * llm_score
        + weights["stylometry"] * stylometry_score
        + weights["phrase"] * phrase_score
    )
    ai = round(max(0.0, min(1.0, ai)), 3)

    conf = confidence(ai)
    if short:
        conf = round(min(conf, SHORT_TEXT_CONF_CAP), 3)

    return {
        "ai_likelihood": ai,
        "attribution": verdict(ai),
        "confidence": conf,
        "weights": weights,
        "short_text": short,
    }
