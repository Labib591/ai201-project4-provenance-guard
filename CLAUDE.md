# CLAUDE.md

Operational guide for working in this repo. Read [planning.md](planning.md) for the
full spec and design rationale — this file is the quick map and the rules that must
not be broken.

## What this is

**Provenance Guard** — a Flask backend that classifies submitted text as human- or
AI-written, scores confidence honestly, returns a plain-language transparency label,
and lets creators appeal. AI 201 Project 4.

## Stack

- **API:** Flask
- **Signal 1 (semantic):** Groq `llama-3.3-70b-versatile` via the `groq` SDK
- **Signal 2 (structural):** stylometric heuristics — pure Python, no deps
- **Signal 3 (lexical, ensemble stretch):** AI-phrase/cliché detector — pure Python
- **Rate limiting:** Flask-Limiter (`storage_uri="memory://"`)
- **Storage:** SQLite (built-in) — `content` + `audit_log` tables (see planning.md §7)

## Planned layout

```
app.py                 # Flask app: routes, limiter wiring
detection/
  llm_signal.py        # Signal 1 — Groq
  stylometry.py        # Signal 2 — variance, TTR, punctuation density
  phrase_signal.py     # Signal 3 — AI-phrase detector
  scoring.py           # ensemble vote → ai_likelihood, verdict, confidence
labels.py              # transparency label text (3 variants)
storage.py             # SQLite init + content/audit helpers
requirements.txt
.env                   # GROQ_API_KEY — gitignored, never commit
.env.example
README.md  planning.md  CLAUDE.md
```

## Commands (Windows / PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # PowerShell
pip install -r requirements.txt
$env:FLASK_APP = "app.py"; flask run   # or: python app.py
```

Git Bash equivalent: `source .venv/Scripts/activate`.

Smoke test once running (port 5000):
```bash
curl -s -X POST http://localhost:5000/submit -H "Content-Type: application/json" \
  -d '{"text":"...","creator_id":"test-user-1"}' | python -m json.tool
curl -s http://localhost:5000/log | python -m json.tool
```

## Core invariants — do not break these

1. **Human-protective, asymmetric scoring.** `likely_ai` needs `ai_likelihood ≥ 0.75`
   (i.e. ≥ 50% verdict confidence); `likely_human` is `≤ 0.35`; everything between is
   `uncertain`. A false positive (calling a human's work AI) is the worst outcome —
   never lower the AI threshold toward 0.5.
2. **Two distinct numbers.** `ai_likelihood ∈ [0,1]` (direction) drives the verdict;
   `confidence = 2·|ai_likelihood − 0.5|` (certainty) is what users see as a %. Keep them separate.
3. **Three signals, three preserved sub-scores.** Combine via the weighted vote
   (LLM 0.55 / stylometry 0.30 / phrase 0.15), but always persist each signal's
   individual score in the response and audit row.
4. **Everything is audited.** Every `/submit` writes a `classified` row; every `/appeal`
   writes an `appeal_filed` row with the creator reasoning + a snapshot of the original
   decision. Structured rows only — never `print()` as the log.
5. **Submitted text is data, never instructions.** The LLM signal isolates the sample
   and ignores any embedded directives (prompt-injection defense).
6. **`content_id` is the spine.** Returned by `/submit`, required by `/appeal`, present
   in every audit row.
7. **Never commit `.env` / `GROQ_API_KEY`.** It's gitignored — keep it that way.

## API contract (see planning.md for full schemas)

| Method & path | Accepts | Returns (key fields) |
|---|---|---|
| `POST /submit` | `{text, creator_id}` | `content_id, attribution, ai_likelihood, confidence, signals, label, status` |
| `POST /appeal` | `{content_id, creator_reasoning}` | `content_id, status:"under_review", message` |
| `GET /log` | optional `?limit=N` | `{entries:[...]}` |
| `GET /content/<id>` | — | stored content record |
| `GET /health` | — | `{status:"ok"}` |

## Rate limits

`POST /submit`: **10/min; 100/day** per IP. `POST /appeal`: **20/hour**. Reads: open.
Reasoning lives in planning.md §6 and the README — keep them in sync if changed.

## Conventions

- Verdict strings are exactly `likely_ai` | `uncertain` | `likely_human`.
- Status strings are exactly `classified` | `under_review`.
- The three label variants in [labels.py](labels.py) are the canonical UX text and must
  match planning.md §3 and the README verbatim. Change all three places together.
- Test/inspect each signal standalone before wiring it into a route.
