# Provenance Guard — Planning & Specification

> A backend service that any creative-sharing platform can plug into to classify
> submitted text as human- or AI-written, score confidence honestly, surface a
> plain-language transparency label, and let creators appeal a verdict.

This document is the **spec written before code** (Milestone 2). It is also the
primary prompting artifact: sections here are fed verbatim to AI tools during
implementation (see [AI Tool Plan](#ai-tool-plan)).

---

## Design north star

Three principles drive every decision below:

1. **A false positive is the worst outcome.** Labeling a human writer's work as
   AI is more damaging than missing some AI text. The scoring is therefore
   *asymmetric and human-protective*: it takes strong evidence to say "likely AI,"
   borderline content defaults to "uncertain," and every creator has an appeal path.
2. **Communicate uncertainty, never fake certainty.** Perfect AI detection is an
   unsolved problem. The system reports a real confidence number and an "uncertain"
   verdict is a *first-class, expected outcome*, not a failure mode.
3. **Every decision is auditable.** Each classification and each appeal writes a
   structured row that records the verdict, the confidence, and every signal's
   individual score.

---

## 1. Detection signals

The pipeline uses **three** distinct signals (the required 2 plus one for the
*ensemble detection* stretch feature). Each captures a genuinely different property
of the text, so the combination is more informative than any one alone.

Every signal returns an **`ai_likelihood ∈ [0,1]`** (1 = reads as AI, 0 = reads as
human) plus a short rationale, so they can be combined on a common scale.

### Signal 1 — LLM classification (Groq `llama-3.3-70b-versatile`) — *semantic*
- **Measures:** holistic semantic and stylistic coherence — does the text *read*
  like AI? The model is prompted to return a structured JSON judgment with an
  `ai_likelihood` and a one-line reason, and explicitly to weigh personal/lived
  detail and idiosyncratic voice as human signals.
- **Why it differs from human writing:** AI prose tends to be evenly hedged,
  topic-balanced, and "complete" in a way human writing rarely is. An LLM is good
  at sensing that gestalt.
- **Blind spot:** It can be fooled by polished formal human writing, by short
  samples, and by adversarial paraphrasing. It is also a potential
  prompt-injection surface — submitted text is data, never instructions (the
  signal prompt isolates the sample and ignores any embedded directives).
- **Output:** `{ ai_likelihood: float, reason: str }`.

### Signal 2 — Stylometric heuristics (pure Python) — *structural / statistical*
Computes measurable distributional properties and maps them to an `ai_likelihood`:
- **Sentence-length variance (burstiness):** humans vary sentence length wildly;
  AI is more uniform. Low variance → more AI-like.
- **Type-token ratio (vocabulary diversity):** measured over a fixed window to
  avoid length bias.
- **Punctuation density & variety:** humans use dashes, ellipses, parentheses,
  and inconsistent spacing; AI punctuation is cleaner and more regular.
- **How combined:** each metric is normalized to a 0–1 "AI-ness" sub-score; the
  signal's output is their mean.
- **Why it differs:** these are objective, content-independent statistics — they
  catch uniformity the LLM might rationalize away.
- **Blind spot:** unreliable on short text (< ~40 words the stats are noise);
  penalizes legitimately uniform human writing (technical, formal, ESL); can be
  gamed by deliberately injecting variance.
- **Output:** `{ ai_likelihood: float, metrics: {variance, ttr, punct_density} }`.

### Signal 3 — AI-phrase / cliché detector (pure Python) — *lexical* — **(ensemble stretch)**
- **Measures:** density of lexical "tells" over-represented in LLM output —
  e.g. *"it's important to note," "delve," "tapestry," "navigate the
  complexities," "in conclusion," "furthermore," "a testament to,"* and the
  rule-of-three list cadence. Score scales with matched-phrase density per 100 words.
- **Why it differs:** this is lexical fingerprinting, orthogonal to both the
  LLM's gestalt and stylometry's distribution stats. A piece can be statistically
  bursty yet riddled with AI clichés, or vice versa.
- **Blind spot:** trivially evaded by editing out the phrases; can false-positive
  on formal essay writing that legitimately uses transitions.
- **Output:** `{ ai_likelihood: float, matched_phrases: [str] }`.

### Combination — weighted ensemble vote
```
ai_likelihood = 0.55 * s_llm  +  0.30 * s_stylometry  +  0.15 * s_phrase
```
- The **LLM is weighted highest** (semantic judgment is the most informative single
  signal) but can never decide alone — the two cheap structural/lexical signals can
  pull a result toward or away from "AI."
- **Disagreement is self-correcting:** when signals diverge, the weighted mean lands
  near 0.5, which falls into the *uncertain* band — exactly the safe outcome.
- **Short-text gate:** under ~40 words, stylometry is unreliable, so its weight is
  redistributed to the LLM and the result's confidence is capped (see §2).
- **Per-signal scores are always preserved** in the response and audit log, so a
  human reviewer can see *why*, not just *what*.

---

## 2. Uncertainty representation

### Two numbers, clearly separated
- **`ai_likelihood ∈ [0,1]`** — the raw ensemble score; the *direction and
  magnitude* of AI-ness. This is what the thresholds operate on.
- **`confidence ∈ [0,1]`** — how *certain* the system is in the resulting verdict,
  defined as:
  ```
  confidence = 2 * | ai_likelihood - 0.5 |
  ```
  Confidence is **1.0 at the extremes** (0 or 1) and **0.0 at dead-center 0.5**.
  This is the number shown to users as a percentage. It answers the user's real
  question — "how sure are you?" — independent of which way the verdict points.

**What `ai_likelihood = 0.6` means:** mild lean toward AI, but inside the uncertain
band → verdict is `uncertain`, and `confidence = 2*|0.6-0.5| = 0.20` → the label
says "we couldn't determine this confidently." We do **not** accuse a human on a
0.6.

### Asymmetric thresholds (human-protective)
| `ai_likelihood` range | Verdict        | Rationale |
|-----------------------|----------------|-----------|
| `>= 0.75`             | `likely_ai`    | High bar — we only render an accusatory verdict at >= 50% verdict confidence (`2*\|0.75-0.5\| = 0.5`). Only strong evidence accuses content of being AI. |
| `0.35 < x < 0.75`     | `uncertain`    | Wide band, much wider on the AI side of 0.5 (0.50→0.75) than the human side (0.35→0.50). Borderline content defaults to "unknown," not "AI." |
| `<= 0.35`             | `likely_human` | Benefit of the doubt is cheaper to give (a false "human" label is far less harmful than a false "AI" one). |

The midpoint is 0.5, but it takes **+0.25** to reach `likely_ai` versus only **−0.15**
to reach `likely_human`. That gap *is* the false-positive protection, encoded in numbers.
*(Validated against real Groq output: the spec's formal-human sample scored
`ai_likelihood ≈ 0.74`, which lands in `uncertain` rather than falsely `likely_ai` —
see the README confidence-scoring section.)*

### Calibration & testing plan
- **Sanity panel:** the four canonical inputs from the spec (clearly-AI,
  clearly-human, formal-human borderline, edited-AI borderline) plus a haiku and an
  ESL-style formal sample. Expectation: clearly-AI ≥ 0.75, clearly-human ≤ 0.35,
  both borderlines land in `uncertain`.
- **Separation check:** clearly-AI minus clearly-human `ai_likelihood` should differ
  by a wide margin (target ≥ 0.4) — proves the score varies meaningfully, isn't a constant.
- **Per-signal print:** when a result defies intuition, log all three sub-scores to
  find which signal misbehaved before touching the weights.

---

## 3. Transparency label design

The label is what a *reader on the platform* sees. It must be plain-language, make
the confidence meaningful to a non-technical person, and — for the AI case — be
worded as an *estimate*, never an accusation. The numeric `confidence` is rendered
as a percentage inside each label.

### Variant A — High-confidence AI (`verdict = likely_ai`)
> **🤖 Likely AI-generated**
> Our analysis suggests this text was probably produced with significant help from
> an AI writing tool (confidence: **{confidence_pct}%**). This is an automated
> estimate, not a verified fact. If you're the creator and you wrote this yourself,
> you can appeal this assessment.

### Variant B — High-confidence human (`verdict = likely_human`)
> **✍️ Likely human-written**
> Our analysis found no strong signs of AI generation in this text
> (confidence: **{confidence_pct}%**). This reflects how the writing reads to our
> system; it is not a guarantee of authorship.

### Variant C — Uncertain (`verdict = uncertain`)
> **❓ Attribution unclear**
> Our analysis couldn't confidently determine whether this text was written by a
> human or an AI — the signals were mixed or the sample was too short to judge.
> We're telling you this honestly rather than guessing. Treat the author as unknown.

*(README will carry the exact verbatim strings as the canonical record; these are
the source of truth.)*

---

## 4. Appeals workflow

- **Who appeals:** the creator of a submission, identified by the `content_id`
  returned at submission time.
- **What they provide:** `content_id` + `creator_reasoning` (free-text explanation,
  e.g. "I'm a non-native speaker and write formally; this is from personal experience").
- **What the system does on receipt:**
  1. Look up the original content record and its decision.
  2. Update `content.status` → **`under_review`**.
  3. Write an audit row with `event_type = "appeal_filed"`, the `appeal_reasoning`,
     and a snapshot of the *original* verdict/confidence/signals so the appeal is
     logged alongside the decision it contests.
  4. Return a confirmation `{ content_id, status: "under_review", message }`.
- **No automated re-classification** (out of scope per spec) — an appeal flags the
  item for a human.
- **What a human reviewer sees** (via `GET /log` filtered to a content_id): the
  original text, the three per-signal scores, the combined `ai_likelihood` and
  `confidence`, the verdict that was shown, and the creator's reasoning — everything
  needed to decide without re-running the pipeline.
- **Appeal endpoint is rate-limited** too (see §6) to prevent appeal spam.

---

## 5. Anticipated edge cases

Specific failure modes, tied to concrete signal blind spots:

1. **Short, repetitive, simple-vocabulary poetry (e.g. a haiku).** Low type-token
   ratio + low sentence-length variance make stylometry scream "uniform → AI," and
   the LLM has too little to judge. *Mitigation:* the < ~40-word gate down-weights
   stylometry and caps confidence, pushing the result to `uncertain` rather than a
   false AI accusation.
2. **Formal / non-native-English (ESL) human writing.** Careful, regular, low-burstiness
   prose with frequent transition words scores high on *both* stylometry and the
   phrase detector — the classic false positive. *Mitigation:* asymmetric thresholds
   keep it out of `likely_ai` unless the LLM also strongly agrees; the appeal path
   exists precisely for this creator (it is the spec's own example appeal).
3. **Human–AI hybrids / lightly-edited AI.** Genuinely ambiguous; *by design* these
   should and do land in `uncertain` — the honest answer.
4. **List-heavy / technical / code-like text.** Recipes, bullet lists, and code break
   sentence-segmentation and punctuation heuristics. Stylometry becomes unreliable;
   the LLM signal dominates and confidence stays modest.
5. **Adversarial evasion (security).** A user who knows the heuristics can inject
   sentence-length variance or strip cliché phrases. Documented as a known limitation;
   the ensemble raises the bar but cannot defeat a determined adversary. Submitted
   text is also treated strictly as data to neutralize prompt-injection against the
   LLM signal.

---

## Architecture

Two flows. Arrows are labeled with what passes between components.

### Submission flow
```
                       POST /submit  { text, creator_id }
                                  │
                                  ▼
                     ┌──────────────────────────┐
                     │  Flask  /submit           │ ◀── Flask-Limiter
                     │  validate → assign UUID   │     (10/min; 100/day per IP)
                     └────────────┬─────────────┘
                                  │ raw text
              ┌───────────────────┼────────────────────┐
              ▼                   ▼                    ▼
      ┌──────────────┐   ┌────────────────┐   ┌──────────────────┐
      │ Signal 1     │   │ Signal 2       │   │ Signal 3         │
      │ LLM (Groq)   │   │ Stylometry     │   │ AI-phrase detect │
      │ semantic     │   │ structural     │   │ lexical tells    │
      └──────┬───────┘   └───────┬────────┘   └────────┬─────────┘
             │ s1∈[0,1]          │ s2∈[0,1]            │ s3∈[0,1]
             └───────────────────┼─────────────────────┘
                                 ▼
                   ┌───────────────────────────────┐
                   │ Confidence scoring             │
                   │ weighted ensemble vote         │
                   │  → ai_likelihood ∈ [0,1]       │
                   │  → verdict (3-way thresholds)  │
                   │  → confidence = 2·|x − 0.5|    │
                   └───────────────┬───────────────┘
                                   │ verdict, ai_likelihood, confidence
                                   ▼
                   ┌───────────────────────────────┐
                   │ Label generator → 1 of 3 texts │
                   └───────────────┬───────────────┘
                                   │
                 ┌─────────────────┴──────────────────┐
                 ▼                                     ▼
     ┌───────────────────────────┐        ┌──────────────────────────┐
     │ SQLite                     │        │ JSON response            │
     │  content row + audit row   │        │ {content_id, attribution,│
     │  (event="classified")      │        │  ai_likelihood,          │
     │  all 3 signal scores       │        │  confidence, label, ...} │
     └───────────────────────────┘        └──────────────────────────┘
```

### Appeal flow
```
        POST /appeal  { content_id, creator_reasoning }
                       │
                       ▼
             ┌──────────────────────────┐
             │ Flask  /appeal            │ ◀── Flask-Limiter (e.g. 20/hour)
             │ validate content_id       │
             └────────────┬─────────────┘
                          │ lookup original decision
                          ▼
             ┌──────────────────────────┐
             │ content.status →          │
             │   "under_review"          │
             └────────────┬─────────────┘
                          │ appeal_reasoning + original verdict snapshot
                          ▼
             ┌──────────────────────────┐
             │ SQLite audit row          │
             │  event="appeal_filed"     │
             └────────────┬─────────────┘
                          ▼
             ┌──────────────────────────┐
             │ JSON: status under_review │
             └──────────────────────────┘
```

**Narrative.** On *submission*, `/submit` validates the body, mints a `content_id`,
fans the raw text out to all three signals, combines their `ai_likelihood` scores
into one ensemble score, derives a 3-way verdict and a confidence number, renders the
matching transparency label, persists a content row + a `classified` audit row in
SQLite, and returns everything to the caller. On *appeal*, `/appeal` looks up the
original decision by `content_id`, flips that content's status to `under_review`,
writes an `appeal_filed` audit row carrying both the creator's reasoning and a
snapshot of the contested verdict, and confirms receipt.

### API surface (contract)
| Method & path | Accepts | Returns |
|---|---|---|
| `POST /submit` | `{ text, creator_id }` | `{ content_id, creator_id, attribution, ai_likelihood, confidence, signals:{llm,stylometry,phrase}, label, status }` |
| `POST /appeal` | `{ content_id, creator_reasoning }` | `{ content_id, status:"under_review", message }` |
| `GET /log` | — (optional `?limit=N`) | `{ entries: [ …structured audit rows… ] }` |
| `GET /content/<id>` | — | the stored content record + current label/status |
| `GET /health` | — | `{ status: "ok" }` |

---

## 6. Rate limiting (plan)

Applied with Flask-Limiter, `storage_uri="memory://"`, keyed on client IP
(`get_remote_address`).

| Endpoint | Limit | Reasoning |
|---|---|---|
| `POST /submit` | **10 / minute; 100 / day** | A real creator submits *their own* work occasionally — a handful of pieces per session, sometimes resubmitting after edits. 10/min absorbs that burst while making script-flooding impossible. 100/day caps sustained abuse. Each submit also calls Groq (latency + cost), so the cap doubles as budget protection. |
| `POST /appeal` | **20 / hour** | Appeals are even rarer per legitimate user; this blocks appeal-spam while never constraining a genuine creator. |
| `GET /log`, `GET /content` | unlimited (read-only) | Documentation/grading visibility; would require auth in production. |

Exceeding a limit returns HTTP **429**. The README will capture a 12-request burst
showing 200s then 429s as evidence.

---

## 7. Data model (SQLite)

**`content`** — current state of each submission
`content_id` (PK) · `creator_id` · `text` · `ai_likelihood` · `confidence` ·
`attribution` · `llm_score` · `stylometry_score` · `phrase_score` · `status`
(`classified` | `under_review`) · `label` · `created_at`

**`audit_log`** — append-only event trail
`id` (PK) · `event_type` (`classified` | `appeal_filed`) · `content_id` ·
`creator_id` · `timestamp` · `attribution` · `ai_likelihood` · `confidence` ·
`llm_score` · `stylometry_score` · `phrase_score` · `status` ·
`appeal_reasoning` (nullable) · `signals_json` (raw per-signal detail)

---

## AI Tool Plan

How each implementation milestone uses an AI tool, what spec to feed it, and how the
output is verified before it's trusted.

### M3 — Submission endpoint + first signal
- **Spec provided:** §1 Detection signals (LLM portion) + the Architecture diagram +
  the API contract table.
- **Ask the tool to generate:** (a) the Flask app skeleton with a `POST /submit` route
  stub returning a hardcoded response, and (b) the `llm_signal()` function returning
  `{ai_likelihood, reason}` from Groq.
- **Verify:** confirm the function *signature returns a 0–1 score* (matches the spec,
  not a bare label); call `llm_signal()` directly on 3 sample inputs and inspect output
  before wiring it into the route; confirm the route shape matches the contract.

### M4 — Second signal + confidence scoring
- **Spec provided:** §1 (stylometry + phrase signals + combination) + §2 Uncertainty
  representation + the diagram.
- **Ask the tool to generate:** the `stylometry()` and `phrase()` signal functions and
  the `score()` function that combines all three into `ai_likelihood`, `verdict`, and
  `confidence`.
- **Verify:** confirm the generated thresholds match §2 *exactly* (0.70 / 0.35,
  `confidence = 2·|x−0.5|`) — AI tools often invent plausible-but-wrong cutoffs; run the
  4 canonical test inputs and confirm scores vary meaningfully and land in the expected
  bands; print per-signal scores on any surprise.

### M5 — Production layer (labels, appeals, rate limit, audit)
- **Spec provided:** §3 Label variants + §4 Appeals workflow + §6 Rate limiting + the diagram.
- **Ask the tool to generate:** the `make_label(verdict, confidence)` function and the
  `POST /appeal` endpoint.
- **Verify:** ask the tool to emit all three label variants and diff them against §3
  verbatim; confirm `/appeal` flips status to `under_review` *and* writes an audit row;
  reach all three labels with crafted inputs; run the 12-request burst to confirm 429s.

---

## Stretch features (committed)

- **[Planned] Ensemble detection (3+ signals).** Implemented via Signal 3 (AI-phrase
  detector) with the documented weighted-vote scheme in §1. Will be documented in the
  README as a completed stretch feature once built.

*(This section is updated before starting any further stretch feature, per the spec.)*
