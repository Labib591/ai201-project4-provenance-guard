"""Provenance Guard — Flask API.

Milestone 3 scope:
  POST /submit       classify text using Signal 1 (Groq LLM), persist + audit it
  GET  /log          recent structured audit-log entries
  GET  /content/<id> fetch a stored content record
  GET  /health       liveness probe

Confidence/label here are provisional: Milestone 3 scores on Signal 1 ALONE.
Milestone 4 adds Signals 2-3 + the ensemble vote; Milestone 5 finalizes the
transparency label, the /appeal endpoint, and full rate-limit behavior.
"""
import json
import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import storage
from detection import scoring
from detection.llm_signal import llm_signal

load_dotenv()

app = Flask(__name__)
storage.init_db()

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

# Provisional until Milestone 5 wires in the real transparency-label generator.
PLACEHOLDER_LABEL = "Provisional — full transparency label added in Milestone 5."


@app.errorhandler(429)
def ratelimit_handler(err):
    return jsonify({"error": "rate limit exceeded", "detail": str(err.description)}), 429


@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "service": "Provenance Guard",
        "status": "ok",
        "endpoints": {
            "POST /submit": "classify text — body: {text, creator_id}",
            "GET /log": "recent audit-log entries (?limit=N)",
            "GET /content/<id>": "fetch a stored content record",
            "GET /health": "liveness probe",
        },
        "note": "/submit is POST-only — use curl or a REST client, not the address bar.",
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    creator_id = (data.get("creator_id") or "").strip()

    if not text:
        return jsonify({"error": "field 'text' is required"}), 400
    if not creator_id:
        return jsonify({"error": "field 'creator_id' is required"}), 400

    content_id = str(uuid.uuid4())

    # --- Signal 1: LLM (Groq) ---
    try:
        s_llm = llm_signal(text)
    except Exception as exc:  # surface signal failure honestly, don't fake a verdict
        return jsonify({"error": "detection signal failed", "detail": str(exc)}), 502
    llm_score = s_llm["ai_likelihood"]

    # --- Milestone 3: provisional scoring on Signal 1 alone (ensemble in M4) ---
    ai_likelihood = llm_score
    attribution = scoring.verdict(ai_likelihood)
    conf = scoring.confidence(ai_likelihood)
    label = PLACEHOLDER_LABEL

    timestamp = storage.utcnow()
    record = {
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "ai_likelihood": ai_likelihood,
        "confidence": conf,
        "attribution": attribution,
        "llm_score": llm_score,
        "stylometry_score": None,
        "phrase_score": None,
        "status": "classified",
        "label": label,
        "created_at": timestamp,
    }
    storage.save_content(record)
    storage.insert_audit({
        "event_type": "classified",
        "content_id": content_id,
        "creator_id": creator_id,
        "timestamp": timestamp,
        "attribution": attribution,
        "ai_likelihood": ai_likelihood,
        "confidence": conf,
        "llm_score": llm_score,
        "stylometry_score": None,
        "phrase_score": None,
        "status": "classified",
        "appeal_reasoning": None,
        "signals_json": json.dumps({"llm": s_llm}),
    })

    return jsonify({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": attribution,
        "ai_likelihood": round(ai_likelihood, 3),
        "confidence": round(conf, 3),
        "signals": {"llm": s_llm},
        "label": label,
        "status": "classified",
    })


@app.route("/log", methods=["GET"])
def get_log():
    limit = request.args.get("limit", default=20, type=int)
    return jsonify({"entries": storage.recent_audit(limit)})


@app.route("/content/<content_id>", methods=["GET"])
def get_content(content_id):
    record = storage.get_content(content_id)
    if not record:
        return jsonify({"error": "content_id not found"}), 404
    return jsonify(record)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
