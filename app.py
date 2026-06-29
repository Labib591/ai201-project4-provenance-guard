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
from flask import Flask, jsonify, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import storage
from detection import scoring
from detection.llm_signal import llm_signal
from detection.phrase_signal import phrase_signal
from detection.stylometry import stylometry_signal
from labels import make_label

load_dotenv()

app = Flask(__name__)
storage.init_db()

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.errorhandler(429)
def ratelimit_handler(err):
    return jsonify({"error": "rate limit exceeded", "detail": str(err.description)}), 429


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/api", methods=["GET"])
def api_info():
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

    # --- Detection signals ---
    try:
        s_llm = llm_signal(text)          # Signal 1: semantic (Groq)
    except Exception as exc:  # surface signal failure honestly, don't fake a verdict
        return jsonify({"error": "detection signal failed", "detail": str(exc)}), 502
    s_sty = stylometry_signal(text)       # Signal 2: structural (pure Python)
    s_phr = phrase_signal(text)           # Signal 3: lexical (pure Python)

    # --- Confidence scoring: weighted ensemble vote (planning.md §1-§2) ---
    word_count = s_sty["metrics"]["word_count"]
    result = scoring.combine(
        s_llm["ai_likelihood"], s_sty["ai_likelihood"], s_phr["ai_likelihood"], word_count
    )
    ai_likelihood = result["ai_likelihood"]
    attribution = result["attribution"]
    conf = result["confidence"]
    label = make_label(attribution, conf)

    signals = {"llm": s_llm, "stylometry": s_sty, "phrase": s_phr}
    signals_json = json.dumps({**signals, "scoring": result})

    timestamp = storage.utcnow()
    record = {
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "ai_likelihood": ai_likelihood,
        "confidence": conf,
        "attribution": attribution,
        "llm_score": s_llm["ai_likelihood"],
        "stylometry_score": s_sty["ai_likelihood"],
        "phrase_score": s_phr["ai_likelihood"],
        "status": "classified",
        "label": label["text"],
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
        "llm_score": s_llm["ai_likelihood"],
        "stylometry_score": s_sty["ai_likelihood"],
        "phrase_score": s_phr["ai_likelihood"],
        "status": "classified",
        "appeal_reasoning": None,
        "signals_json": signals_json,
    })

    return jsonify({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": attribution,
        "ai_likelihood": ai_likelihood,
        "confidence": conf,
        "signals": signals,
        "scoring": result,
        "label": label,
        "status": "classified",
    })


@app.route("/appeal", methods=["POST"])
@limiter.limit("20 per hour")
def appeal():
    data = request.get_json(silent=True) or {}
    content_id = (data.get("content_id") or "").strip()
    reasoning = (data.get("creator_reasoning") or "").strip()

    if not content_id:
        return jsonify({"error": "field 'content_id' is required"}), 400
    if not reasoning:
        return jsonify({"error": "field 'creator_reasoning' is required"}), 400

    record = storage.get_content(content_id)
    if not record:
        return jsonify({"error": "content_id not found"}), 404

    # Flag the content for human review.
    storage.update_status(content_id, "under_review")

    # Log the appeal alongside a snapshot of the original decision it contests.
    timestamp = storage.utcnow()
    storage.insert_audit({
        "event_type": "appeal_filed",
        "content_id": content_id,
        "creator_id": record["creator_id"],
        "timestamp": timestamp,
        "attribution": record["attribution"],
        "ai_likelihood": record["ai_likelihood"],
        "confidence": record["confidence"],
        "llm_score": record["llm_score"],
        "stylometry_score": record["stylometry_score"],
        "phrase_score": record["phrase_score"],
        "status": "under_review",
        "appeal_reasoning": reasoning,
        "signals_json": None,
    })

    return jsonify({
        "content_id": content_id,
        "status": "under_review",
        "message": "Appeal received. This content has been flagged for human review.",
        "original_decision": {
            "attribution": record["attribution"],
            "confidence": record["confidence"],
        },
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
