# Provenance Guard

A backend service that any creative-sharing platform can plug into to classify
submitted text as human- or AI-written, score confidence honestly, surface a
plain-language transparency label, and let creators appeal a verdict.

> **Status: in progress.** Milestones 3-5 complete (submission endpoint, all three
> detection signals, weighted-ensemble confidence scoring, transparency labels,
> appeals workflow, rate limiting, and a structured SQLite audit log — plus a
> browser UI). The full design lives in [planning.md](planning.md). This README is
> finalized in Milestone 6.

## Quick start

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash);  .venv\Scripts\Activate.ps1 in PowerShell
pip install -r requirements.txt
cp .env.example .env                 # then add your GROQ_API_KEY
python app.py                        # serves on http://127.0.0.1:5000
```

Then open **http://127.0.0.1:5000/** in a browser for the interactive UI (paste text,
or use the one-click sample buttons, and see the label + per-signal breakdown).

For local testing without a Groq key, set `MOCK_LLM=1` (deterministic stub for Signal 1).

## Endpoints (current)

| Method & path | Body | Purpose |
|---|---|---|
| `GET /` | — | Browser UI for testing |
| `POST /submit` | `{ "text": "...", "creator_id": "..." }` | Classify text → `content_id`, attribution, confidence, label |
| `POST /appeal` | `{ "content_id": "...", "creator_reasoning": "..." }` | Contest a verdict → status `under_review`, logged with the original decision |
| `GET /log` | — (`?limit=N`) | Recent structured audit-log entries |
| `GET /content/<id>` | — | Fetch a stored content record |
| `GET /api` | — | JSON endpoint listing |
| `GET /health` | — | Liveness probe |

```bash
curl -s -X POST http://localhost:5000/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "The sun dipped below the horizon...", "creator_id": "test-user-1"}' | python -m json.tool
```

## Detection signals

1. **LLM classification (Groq `llama-3.3-70b-versatile`)** — semantic *(live)*
2. **Stylometric heuristics** — structural: burstiness, punctuation, TTR *(live)*
3. **AI-phrase / cliché detector** — lexical, ensemble stretch *(live)*

Combined via a weighted vote (LLM 0.55 / stylometry 0.30 / phrase 0.15) into a
single `ai_likelihood`, with asymmetric human-protective thresholds and a
short-text gate. See [planning.md](planning.md) §1-§2.

See [planning.md](planning.md) for the full spec, scoring model, label variants,
appeals workflow, rate-limit reasoning, and architecture diagram.

## TODO (Milestone 6 — README sections required by spec)

- [ ] Detection-signal rationale (why these signals, what each misses)
- [ ] Confidence-scoring explanation + two example submissions (high vs low confidence)
- [ ] All three transparency-label variants (verbatim text)
- [ ] Appeals workflow + sample
- [ ] Rate-limit values + reasoning + 429 evidence
- [ ] Audit-log sample (≥ 3 entries)
- [ ] Known limitations, spec reflection, AI-usage section
