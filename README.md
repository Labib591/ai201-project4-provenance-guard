# Provenance Guard

A backend service that any creative-sharing platform can plug into to classify
submitted text as human- or AI-written, **score confidence honestly**, surface a
plain-language **transparency label** to readers, and give creators an **appeals**
path when they believe they were misclassified — all backed by rate limiting and a
structured audit log.

Built on Flask + Groq (`llama-3.3-70b-versatile`) + pure-Python heuristics + SQLite.
The full pre-code design lives in [planning.md](planning.md); this README is the
canonical record of what was built and why.

---

## What it does

A single piece of text flows through the system like this:

```
POST /submit → 3 detection signals → weighted ensemble → confidence scoring
            → transparency label → SQLite (content + audit) → JSON response
```

1. A creator submits `{ text, creator_id }` to `POST /submit` (rate-limited).
2. Three independent **signals** each score the text on a 0–1 "AI-likelihood" scale.
3. A weighted **ensemble** combines them into one `ai_likelihood`, then derives a
   3-way **verdict** and a **confidence** number.
4. A **transparency label** (one of three variants) is generated from that verdict.
5. The decision — with every signal score — is written to a structured **audit log**.
6. If the creator disagrees, `POST /appeal` flips the content to `under_review` and
   logs the appeal alongside the original decision.

There's also a **browser UI** at `/` for interactive testing.

---

## Quick start

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash);  .venv\Scripts\Activate.ps1 in PowerShell
pip install -r requirements.txt
cp .env.example .env                 # then add your GROQ_API_KEY
python app.py                        # serves on http://127.0.0.1:5000
```

Open **http://127.0.0.1:5000/** for the UI (paste text or use the one-click sample
buttons, see the label + per-signal breakdown, and file an appeal).

For local testing without a Groq key, set `MOCK_LLM=1` — Signal 1 falls back to a
deterministic stub (clearly labeled; not a real detector).

```bash
curl -s -X POST http://localhost:5000/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "The sun dipped below the horizon...", "creator_id": "test-user-1"}' | python -m json.tool
```

---

## Architecture

The submission and appeal flows, with every component and what passes between them,
are diagrammed in [planning.md → Architecture](planning.md#architecture) (ASCII).
In brief: `/submit` fans raw text out to the three signals, combines their scores
into one `ai_likelihood`, derives a verdict + confidence, renders a label, and
persists a `content` row plus a `classified` audit row. `/appeal` looks up the
original decision by `content_id`, flips the status to `under_review`, and writes an
`appeal_filed` audit row carrying the creator's reasoning and a snapshot of the
contested verdict.

### API endpoints

| Method & path | Body | Purpose |
|---|---|---|
| `GET /` | — | Browser UI for testing |
| `POST /submit` | `{ "text": "...", "creator_id": "..." }` | Classify text → `content_id`, attribution, confidence, label, per-signal scores |
| `POST /appeal` | `{ "content_id": "...", "creator_reasoning": "..." }` | Contest a verdict → status `under_review`, logged with the original decision |
| `GET /log` | — (`?limit=N`) | Recent structured audit-log entries |
| `GET /content/<id>` | — | Fetch a stored content record |
| `GET /api` | — | JSON endpoint listing |
| `GET /health` | — | Liveness probe |

---

## Detection signals

The pipeline uses **three distinct signals** that capture genuinely different
properties of the text. Distinctness matters: if two signals measured the same
thing, combining them would add confidence without adding information.

### Signal 1 — LLM classification (Groq `llama-3.3-70b-versatile`) · *semantic*
- **Captures:** holistic semantic and stylistic coherence — does the text *read*
  like AI? The model returns a structured `{ai_likelihood, reason}` judgment.
- **Why chosen:** AI prose tends to be evenly hedged, balanced, and "complete" in a
  way human writing rarely is. An LLM senses that gestalt better than any formula.
- **What it misses:** polished formal/academic/non-native writing can fool it (it
  did — see [Confidence scoring](#confidence-scoring)); short samples give it little
  to judge; it can't see statistical uniformity directly. The submitted text is
  treated strictly as untrusted **data** — embedded instructions are ignored
  (prompt-injection defense).

### Signal 2 — Stylometric heuristics (pure Python) · *structural*
- **Captures:** content-independent distribution statistics, blended into one score:
  - **Burstiness** — sentence-length coefficient of variation. Humans mix short and
    long sentences (high CV); AI is uniform (low CV → AI). *(sub-weight 0.55)*
  - **Punctuation density** — expressive marks (`— ; : ! ? ( ) … '`) per word.
    Humans punctuate irregularly; AI is clean (low density → AI). *(0.30)*
  - **Type-token ratio** — lexical diversity over a 100-word window; returns neutral
    below 60 tokens to avoid short-text saturation. *(0.15)*
- **Why chosen:** objective and model-free — it catches uniformity the LLM might
  rationalize away, and it's free.
- **What it misses:** unreliable on short text (the scorer's short-text gate drops it
  there); **penalizes legitimately uniform human writing** (formal, technical, ESL);
  gameable by deliberately varying sentence length.

### Signal 3 — AI-phrase / cliché detector (pure Python) · *lexical* · **(ensemble stretch)**
- **Captures:** density of lexical "tells" over-represented in LLM output
  (*"it's important to note," "furthermore," "delve into," "paradigm shift,"
  "tapestry"…*), scored per 100 words.
- **Why chosen:** lexical fingerprinting is orthogonal to both the LLM gestalt and
  the distribution stats — a passage can be bursty yet cliché-ridden, or vice versa.
- **What it misses:** trivially evaded by editing the phrases out; can lightly
  false-positive on formal essays. It carries the **smallest weight (0.15)** precisely
  because it's the easiest to game.

---

## Confidence scoring

### The model — two numbers, deliberately separate
- **`ai_likelihood ∈ [0,1]`** — the ensemble score (direction + magnitude of AI-ness):
  ```
  ai_likelihood = 0.55·LLM + 0.30·stylometry + 0.15·phrase
  ```
  The LLM dominates but can never decide alone; when signals disagree the mean lands
  near 0.5 → the safe "uncertain" band. (Short text < 40 words: stylometry's weight is
  redistributed to the LLM and confidence is capped at 0.5.)
- **`confidence ∈ [0,1]`** — how *certain* we are of the verdict, `2·|ai_likelihood − 0.5|`.
  It's **1.0 at the extremes, 0.0 at dead-center 0.5**, and is what users see as a `%`.
  It answers "how sure are you?" independent of which way the verdict points.

This split is a design decision, not a technical one: a single number can't honestly
express both *which way* and *how sure*. An `ai_likelihood` of 0.6 means "mild AI
lean, but uncertain" → `confidence = 0.20`, and we do **not** accuse a human on a 0.6.

### Asymmetric, human-protective thresholds
A false positive (labeling a human's work as AI) is the worst outcome on a writing
platform, so the thresholds are deliberately lopsided:

| `ai_likelihood` | Verdict | |
|---|---|---|
| `≥ 0.75` | `likely_ai` | needs **≥ 50% verdict confidence** — strong evidence to accuse |
| `0.35 – 0.75` | `uncertain` | wide band, much wider on the AI side of 0.5 |
| `≤ 0.35` | `likely_human` | benefit of the doubt is cheap to give |

It takes **+0.25** above the midpoint to reach `likely_ai` but only **−0.15** to reach
`likely_human`. That gap *is* the false-positive protection, encoded in numbers.

### How I tested that the scores are meaningful
Calibration was checked against the spec's four canonical inputs (run on the **live
Groq model**), plus a haiku and `combine()` unit tests:

| Input | LLM | Stylometry | Phrase | **ai_likelihood** | Verdict | Confidence |
|---|---|---|---|---|---|---|
| Clearly AI | 0.80 | 0.77 | 0.95 | **0.813** | `likely_ai` | 63% |
| Clearly human | 0.20 | 0.37 | 0.15 | **0.244** | `likely_human` | 51% |
| Formal human (borderline) | 0.70 | 0.92 | 0.15 | **0.683** | `uncertain` | 37% |
| Lightly-edited AI (borderline) | 0.60 | 0.70 | 0.15 | **0.532** | `uncertain` | 6% |

- **Separation:** clearly-AI − clearly-human = **0.569** — the score varies
  meaningfully, it isn't a near-constant.
- **`combine()` unit tests** confirm all three bands and the short-text cap.
- **A real false positive caught and fixed:** in the first live run, the *formal
  human* sample scored `likely_ai` (the LLM rated it 0.80 — formality fooled it).
  Since that's the exact harm the project warns about, I fixed it at the root: a
  calibration instruction in the LLM prompt (formality alone ≠ AI; return ~0.5 when
  unsure) dropped its score to 0.70, and raising the AI threshold 0.70 → 0.75 added a
  safety margin. Both borderlines now correctly land `uncertain`.

### Two example submissions (high vs. low confidence)
**High confidence — `likely_ai`, confidence 63%:**
> *"Artificial intelligence represents a transformative paradigm shift… It is
> important to note… Furthermore, stakeholders across various sectors must
> collaborate…"*
> `ai_likelihood = 0.813` · LLM 0.80, stylometry 0.77, phrase 0.95 (matched
> "important to note", "furthermore", "essential to", "paradigm shift", "transformative").

**Low confidence — `uncertain`, confidence 6%:**
> *"I've been thinking a lot about remote work lately. There are genuine tradeoffs —
> flexibility and no commute on one side, isolation and blurred work-life boundaries
> on the other. Studies show productivity varies widely…"*
> `ai_likelihood = 0.532` · LLM 0.60, stylometry 0.70, phrase 0.15 — the signals pull
> in different directions, so the system says "unclear" rather than guessing.

---

## Transparency labels

Three variants, driven by the verdict. The AI variant is worded as an **estimate,
never an accusation**, and always points to the appeal path. `{confidence}` is the
rounded confidence percentage. (Defined in [labels.py](labels.py); source of truth.)

| Variant | Shown when | Exact text |
|---|---|---|
| **High-confidence AI** | `verdict = likely_ai` | **🤖 Likely AI-generated** — "Our analysis suggests this text was probably produced with significant help from an AI writing tool (confidence: {confidence}%). This is an automated estimate, not a verified fact. If you're the creator and you wrote this yourself, you can appeal this assessment." |
| **High-confidence human** | `verdict = likely_human` | **✍️ Likely human-written** — "Our analysis found no strong signs of AI generation in this text (confidence: {confidence}%). This reflects how the writing reads to our system; it is not a guarantee of authorship." |
| **Uncertain** | `verdict = uncertain` | **❓ Attribution unclear** — "Our analysis couldn't confidently determine whether this text was written by a human or an AI — the signals were mixed or the sample was too short to judge. We're telling you this honestly rather than guessing. Treat the author as unknown." |

Rendered example (high-confidence AI at 63%):
> 🤖 **Likely AI-generated** — Our analysis suggests this text was probably produced
> with significant help from an AI writing tool (confidence: 63%). This is an
> automated estimate, not a verified fact. If you're the creator and you wrote this
> yourself, you can appeal this assessment.

---

## Appeals workflow

Any creator who disagrees with a verdict can appeal using the `content_id` from their
`/submit` response. On receipt, `POST /appeal`:
1. validates the `content_id` (404 if unknown) and `creator_reasoning` (400 if missing);
2. flips the content's `status` → **`under_review`**;
3. writes an `appeal_filed` audit row containing the creator's reasoning **and a
   snapshot of the original decision** (verdict, confidence, all three signal scores);
4. returns a confirmation with the original decision.

No automated re-classification — an appeal flags the item for a human reviewer, who
can see everything they need from `GET /log` without re-running the pipeline.

```bash
curl -s -X POST http://localhost:5000/appeal \
  -H "Content-Type: application/json" \
  -d '{"content_id": "16e9f326-...", "creator_reasoning": "I wrote this myself; English is my second language and my academic style reads as formal, but it is my own work."}'
```
```json
{
  "content_id": "16e9f326-8356-4d97-ae9c-11158ecd6711",
  "status": "under_review",
  "message": "Appeal received. This content has been flagged for human review.",
  "original_decision": { "attribution": "uncertain", "confidence": 0.366 }
}
```

---

## Rate limiting

Applied with Flask-Limiter (`memory://`), keyed on client IP.

| Endpoint | Limit | Reasoning |
|---|---|---|
| `POST /submit` | **10 / minute; 100 / day** | A real creator submits *their own* work occasionally — a few pieces per session, sometimes resubmitting after edits. 10/min absorbs that burst while making script-flooding impossible; 100/day caps sustained abuse. Each submit also calls Groq (latency + cost), so the cap doubles as budget protection. |
| `POST /appeal` | **20 / hour** | Appeals are even rarer per legitimate user; this blocks appeal-spam without ever constraining a genuine creator. |
| reads (`/log`, `/content`) | unlimited | documentation/grading visibility; would require auth in production. |

Exceeding a limit returns **HTTP 429**. Evidence — 12 rapid `POST /submit` (limit 10/min):
```
request  1 -> 200      request  7 -> 200
request  2 -> 200      request  8 -> 200
request  3 -> 200      request  9 -> 200
request  4 -> 200      request 10 -> 200
request  5 -> 200      request 11 -> 429
request  6 -> 200      request 12 -> 429
200s: 10  |  429s: 2
```

---

## Audit log

Every classification and every appeal is captured as a structured row in the SQLite
`audit_log` table (schema in [planning.md §7](planning.md)). Each row records the
timestamp, `content_id`, `creator_id`, event type, verdict, confidence, **all three
individual signal scores**, status, and (for appeals) the creator's reasoning. The
full per-signal detail (including the LLM's reason and matched phrases) is stored in
`signals_json`. Retrievable via `GET /log`.

Real sample (`GET /log`, newest first — two classifications and one appeal):
```json
{ "event_type": "appeal_filed", "content_id": "16e9f326-…", "creator_id": "dr-okafor",
  "attribution": "uncertain", "ai_likelihood": 0.683, "confidence": 0.366,
  "llm_score": 0.7, "stylometry_score": 0.918, "phrase_score": 0.15,
  "status": "under_review",
  "appeal_reasoning": "I wrote this economics summary myself. English is my second language and my academic style reads as formal, but it is my own work.",
  "timestamp": "2026-06-29T03:11:05.169930+00:00" }

{ "event_type": "classified", "content_id": "16e9f326-…", "creator_id": "dr-okafor",
  "attribution": "uncertain", "ai_likelihood": 0.683, "confidence": 0.366,
  "llm_score": 0.7, "stylometry_score": 0.918, "phrase_score": 0.15,
  "status": "classified", "appeal_reasoning": null,
  "timestamp": "2026-06-29T03:11:05.129713+00:00" }

{ "event_type": "classified", "content_id": "372471b8-…", "creator_id": "alex-ai",
  "attribution": "likely_ai", "ai_likelihood": 0.813, "confidence": 0.626,
  "llm_score": 0.8, "stylometry_score": 0.767, "phrase_score": 0.95,
  "status": "classified", "appeal_reasoning": null,
  "timestamp": "2026-06-29T03:11:04.347261+00:00" }
```
(The first two rows share a `content_id`: the same submission, first classified
`uncertain`, then appealed and moved to `under_review`.)

---

## Stretch feature: ensemble detection (3 signals)

Implemented. Beyond the required two signals, **Signal 3 (AI-phrase detector)** adds a
third, lexical perspective. The three are combined by a **documented weighted vote** —
`0.55·LLM + 0.30·stylometry + 0.15·phrase` — chosen so the most informative signal
(the LLM) leads, the cheap structural/lexical signals can pull the result toward or
away from "AI," and signal *disagreement* naturally produces an `uncertain` verdict.
Weights and the short-text gate are visible in every `/submit` response under `scoring`.

---

## Known limitations

Detection isn't perfect — that's why the system surfaces uncertainty and offers
appeals. Specific content it will likely get wrong:

1. **Formal, academic, or non-native-English (ESL) human writing.** This is the
   system's hardest case, and it's tied directly to the signals: low-burstiness,
   cleanly-punctuated prose scores high on **stylometry** (the formal-human sample
   above scored 0.918), and the **LLM** reads "balanced, complete" academic prose as
   AI-ish (0.70 even after calibration). The asymmetric threshold keeps such writing
   out of `likely_ai`, but it lands in `uncertain` rather than `likely_human` — so a
   careful human writer still gets an "unclear" label. The appeal path exists for
   exactly this person.
2. **Short, repetitive, simple-vocabulary poetry (e.g. a haiku).** Under ~40 words the
   **stylometry** signal is statistical noise and the **LLM** has little to judge, so
   the short-text gate caps confidence and the result leans on a single weak signal.
   Heavy repetition can also depress lexical diversity in ways the heuristics aren't
   built to interpret as art.
3. **Adversarial evasion.** A user who knows the heuristics can inject sentence-length
   variance to beat **stylometry** and strip cliché phrases to beat the **phrase
   detector**. The ensemble raises the bar but can't defeat a determined adversary.

---

## Spec reflection

- **How the spec guided the build:** Writing the *uncertainty representation* section
  of [planning.md](planning.md) before any code forced me to answer "what does 0.6
  mean to a user?" up front. That's where the two-number model (`ai_likelihood` vs.
  `confidence`) and the asymmetric, human-protective thresholds were *designed* rather
  than retrofitted — the implementation just encoded decisions the spec had already
  made.
- **Where the implementation diverged, and why:** The plan set the `likely_ai`
  threshold at **0.70**. Real Groq testing then produced the formal-human false
  positive the project is built to avoid, so I raised it to **0.75** and added an LLM
  calibration instruction — a data-driven change the spec couldn't have anticipated.
  I also diverged from the spec's example audit schema, which used a single
  `confidence` field roughly equal to the AI score; I split it into `ai_likelihood`
  (direction) + `confidence` (certainty) because one number can't honestly carry both.

---

## AI usage

This project was implemented with AI assistance (Claude Code), directed against the
[planning.md](planning.md) spec. Specific instances:

1. **Stylometry signal + ensemble scoring.** I directed the tool to generate Signal 2
   and `combine()` from the detection-signals and uncertainty sections. It produced a
   working type-token-ratio metric that **saturated to 1.0 on every short input** (a
   length artifact, since passages under ~100 words rarely repeat words). I overrode
   it by making TTR return neutral below 60 tokens, so it stops biasing short human
   text toward "AI."
2. **LLM signal + thresholds — and the false-positive fix.** I directed generation of
   the Groq signal and the scoring thresholds, then ran the canonical inputs against
   the live model. When the formal-human sample came back `likely_ai`, I directed a
   root-cause fix rather than accepting the output: added a calibration instruction to
   the system prompt and raised the AI threshold to 0.75, overriding the spec's 0.70
   because real data showed it under-protected human writers.
3. **Flask skeleton + storage.** I directed generation of the app skeleton and SQLite
   layer, then revised it: provisioned all three signal-score columns up front to
   avoid a later migration, and changed the connection handling to explicitly close
   SQLite connections (the generated code leaked them, which locked the DB file on
   Windows).

---

## Project structure

```
app.py                 # Flask app: routes, rate limiter, request handling
detection/
  llm_signal.py        # Signal 1 — Groq (semantic)
  stylometry.py        # Signal 2 — burstiness, punctuation, TTR (structural)
  phrase_signal.py     # Signal 3 — AI-cliché detector (lexical, ensemble)
  scoring.py           # ensemble vote → ai_likelihood, verdict, confidence
labels.py              # the three transparency-label variants
storage.py             # SQLite: content + audit_log tables
templates/index.html   # browser UI
planning.md            # full pre-code spec + architecture diagram
CLAUDE.md              # operational guide + core invariants
```

---

## Portfolio walkthrough

A short (~2-minute) video walkthrough demonstrates the system end-to-end (submit a
sample, read the label and signal breakdown, file an appeal, view the audit log) and
talks through the key design decisions — the two-number confidence model, the
asymmetric thresholds, and the false-positive fix.

> _Walkthrough link: (add your recording here)_
