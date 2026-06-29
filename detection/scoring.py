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

AI_THRESHOLD = 0.70
HUMAN_THRESHOLD = 0.35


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
