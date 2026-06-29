"""Detection pipeline: signals + scoring.

Signal 1 (llm_signal)  : semantic   — Groq llama-3.3-70b-versatile   [Milestone 3]
Signal 2 (stylometry)  : structural — pure-Python heuristics         [Milestone 4]
Signal 3 (phrase)      : lexical    — AI cliché detector (ensemble)  [Milestone 4]
scoring                : combine signals -> ai_likelihood/verdict/confidence
"""
