"""Transparency labels — the plain-language verdict shown to a reader.

Maps a (verdict, confidence) pair to one of three label variants (planning.md §3).
The AI variant is deliberately worded as an *estimate*, never an accusation —
labeling a human's work as AI is the worst outcome, so the text stays careful and
always points to the appeal path.

make_label() returns a structured dict so the UI can style by variant; the flat
`text` field is the canonical single-string label for logs/READMEs.
"""


def make_label(verdict, confidence):
    pct = round(confidence * 100)

    if verdict == "likely_ai":
        title = "🤖 Likely AI-generated"
        body = (
            f"Our analysis suggests this text was probably produced with significant "
            f"help from an AI writing tool (confidence: {pct}%). This is an automated "
            f"estimate, not a verified fact. If you're the creator and you wrote this "
            f"yourself, you can appeal this assessment."
        )
    elif verdict == "likely_human":
        title = "✍️ Likely human-written"
        body = (
            f"Our analysis found no strong signs of AI generation in this text "
            f"(confidence: {pct}%). This reflects how the writing reads to our system; "
            f"it is not a guarantee of authorship."
        )
    else:  # uncertain
        title = "❓ Attribution unclear"
        body = (
            "Our analysis couldn't confidently determine whether this text was written "
            "by a human or an AI — the signals were mixed or the sample was too short "
            "to judge. We're telling you this honestly rather than guessing. Treat the "
            "author as unknown."
        )

    return {
        "variant": verdict,
        "title": title,
        "body": body,
        "confidence_pct": pct,
        "text": f"{title} — {body}",
    }
