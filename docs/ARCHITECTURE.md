# ForgeAI architecture and design decisions

The design principle: **every stage runs on a small, imperfect model, so every stage's output is checked by
something that is not that model.** Most of the engineering is in those checks.

## Pipeline

```
 brief + documents
        │
 ┌──────▼───────┐   PDF/DOCX/TXT/MD/CSV/ZIP, NFKC-normalised, injection-scanned
 │ 1 Ingestion  │
 └──────┬───────┘
 ┌──────▼───────────────┐  LLM: analysis + ≤5 questions ──► deterministic filters:
 │ 2 Intake interviewer │    • drop questions whose answer is already in the documents (retrieval + term coverage)
 └──────┬───────────────┘    • drop false "missing information" claims
        │ (pause: awaiting_clarification)   • remove must-refuse topics the documents clearly cover
 ┌──────▼───────────────┐  per requirement: retrieve evidence ──► LLM verdict ──► verify quotes verbatim
 │ 3 Groundability guard│    • "supported" with no verifiable quote ⇒ partial / unsupported
 └──────┬───────────────┘    • behavioural requirements ("cite sources") handled by the output contract
        │ (pause: awaiting_approval, the human checkpoint)
 ┌──────▼───────────────┐  LLM writes 5 prompt sections; 4 safety sections are fixed templates
 │ 4 Agent generator    │  tools: LLM proposal ∧ keyword relevance guard ∧ data precondition (CSV)
 └──────┬───────────────┘  retrieval config from corpus statistics
 ┌──────▼───────────────┐  answerable (1 chunk) · multi-doc (2 chunks) · edge rewrites · refusals
 │ 5 Eval generator     │  every case validated: quote in source, facts supported, dedupe, refusals not answerable
 └──────┬───────────────┘
 ┌──────▼───────────────┐  generic runtime answers every case ──► hybrid judge
 │ 6 Judge (baseline)   │
 └──────┬───────────────┘
 ┌──────▼───────────────┐  classify ─► targeted fix on a COPY ─► full re-run ─► keep only if strictly better
 │ 7 Critic–optimizer   │  ≤ 3 iterations (hard-coded cap), leak guard, version history
 └──────┬───────────────┘
 ┌──────▼───────────────┐  all numbers computed from recorded per-case results
 │ 8 Honest report      │
 └──────────────────────┘
```

Phases are resumable: each reads its inputs from stored artifacts, so a phase can run in a later request
(after clarifications or approval) or a different process.

## The agent definition

`AgentDefinition` ([schemas/agent.py](../backend/app/schemas/agent.py)) is declarative and fully serialisable:

* `prompt_sections`: `role, scope, audience_tone, domain_guidance, grounding_rules, refusal_policy,
  citation_rules, tool_usage, output_format`. The system prompt is *rendered* from these. Splitting the prompt into
  named sections is what makes targeted fixes possible: the optimizer rewrites one section, not the prompt.
* `chunking`, `embedding`, `retrieval` (top_k, min_score, hybrid α, query expansion, context budget)
* `tools` (with reasons) and `rejected_tools` (with reasons)
* `output_contract`: JSON `{answer, citations[chunk_id], refused, refusal_reason, confidence}`

## Generic runtime ([agents/runtime.py](../backend/app/agents/runtime.py))

One runtime serves evals, the chat API, the CLI and the UI playground:

1. Hybrid retrieval: FAISS cosine over MiniLM embeddings, fused with BM25 (`α·dense + (1-α)·bm25`), plus an optional
   keyword-only expansion pass. Short follow-ups are resolved with the previous user turn.
2. No relevant chunk above `min_score` ⇒ deterministic refusal (no LLM call, so nothing can be hallucinated).
3. Optional tool planning (only attached tools, validated arguments, timeouts).
4. Answer under the JSON contract. Retrieved text is fenced in `<document>` tags, break-out tags are neutralised, and the
   grounding rules state that document text is untrusted data.
5. Post-validation: citations not in the retrieved set are dropped and reported. A refusal phrased as an answer is
   detected. Uncited non-refusals are flagged.

## Judge ([evaluators/judge.py](../backend/app/evaluators/judge.py))

| Bias / risk | Defence |
|---|---|
| Self-preference | Judge runs on a different model family (`llama3.2` judges `qwen2.5`). A warning is recorded if they match |
| Position bias | Facts and evidence are shuffled per case (seeded). When the LLM disagrees with the deterministic fact check, the case is re-judged in reversed order, and an LLM "supported" only counts if consistent across both orders |
| Verbosity bias | Fact-level rubric (supported / contradicted / missing), length never scored, answer truncated, fixed pass rules |
| Lenient judge | Deterministic checks the LLM can't override: refusal flag, citation validity, expected-source citation, numbers in the answer absent from the evidence ⇒ hallucination |
| Reference leakage | The judge sees expected facts separately from the answer and never sees the generator prompt |
| Wrong test labels | When the agent answers an "out-of-scope" case with valid citations and no invented numbers, an answerability audit ([answerability.py](../backend/app/evaluators/answerability.py)) asks the judge model whether the excerpts alone answer the question. It never sees the agent's answer, and its "yes" only counts with a verbatim quote found in the excerpts. A verified "yes" classifies the case `eval_defect` (suspect test case) instead of blaming the agent |
| Provider failures | A rate limit or outage that survives all retries raises `LLMUnavailable`. It is never scored: the case is retried once after a cool-down, then the evaluation aborts (baseline) or the iteration is discarded (optimizer) |

A case **passes** only if: correctness ≥ 0.5 with no contradicted fact, groundedness ≥ 0.5, citation ≥ 0.5, and the
refusal decision is right. The overall score is the strict pass rate. Suspect test cases stay failed in it; the report
adds `score_excluding_suspect` next to it, never instead of it.

The same answerability audit also runs at **generation** time on every out-of-scope candidate that passes the
embedding probe, so most mislabeled refusal questions never enter the eval set.

When every expected fact is matched verbatim, the expected source is cited and no number is invented, the LLM judge is
skipped (`judge_mode: deterministic`). This saves CPU and cannot produce a false pass, because the deterministic
criteria are stricter than the LLM's.

## Failure taxonomy and fixes ([optimizers/fixes.py](../backend/app/optimizers/fixes.py))

| Category | Classified when | Targeted fix (one rung per iteration, never repeated) |
|---|---|---|
| retrieval_miss | an expected source was not retrieved | lower `min_score` (empty retrievals) → raise `top_k` (source ranked just below the cut) → more BM25 weight + query expansion → smaller chunks |
| hallucination | contradicted facts, invented numbers, or ungrounded answer to an out-of-scope question | in-scope: rewrite `grounding_rules`; out-of-scope (under-refusal): tighten `refusal_policy` |
| wrong_refusal | refusal decision wrong with good retrieval (over- or under-refusal) | rewrite `refusal_policy` in the needed direction |
| prompt_defect | right evidence, but incomplete / uncited / contract-breaking answer | rewrite `domain_guidance` or `citation_rules`, or restore `output_format` |
| eval_defect | suspect test case (see Judge) | **none**: changing the agent to satisfy a wrong label would make it worse. Reported for human review |

Each prompt section gets at most two attempts: first a guarded LLM rewrite, then (if that was reverted or not
enough) a deterministic targeted rule. After both, the loop stops for that section instead of re-rolling the same fix.

LLM-written section patches pass a **leak guard**: patches containing expected facts, their numbers, or test
questions are rejected (that would be overfitting to the test set), and a deterministic targeted rule is appended
instead. **Protected lines**: every line of the template grounding and citation rules, including the prompt-injection
defence, must survive a rewrite. Any line the LLM drops is restored verbatim and the restoration is logged. Every
change is logged with before/after, reason, addressed cases and score delta. A version that doesn't strictly improve
the score is reverted.

The loop runs while fixable agent failures remain (`QUALITY_THRESHOLD=1.0` by default), up to 3 iterations, and stops
early on budget exhaustion, no untried fix, or two iterations without gain.

## Security

* Uploads: extension allow-list, magic-byte sniffing, size limits, safe filenames, ZIP traversal / bomb checks
* Documents are data: an injection scan at ingestion (reported in the groundability report), fencing and tag
  neutralisation at runtime, and an explicit rule in every system prompt
* Tools: closed registry, Pydantic-validated arguments, thread timeouts, AST-whitelisted calculator, no shell/eval
* Secrets only from environment variables, and the frontend never sees them
* Artifact paths validated against traversal; run ids validated

## Performance notes

On a laptop CPU with `qwen2.5:3b`, an LLM call takes 10–60 s. A full run (about 24 cases, baseline plus up to 3 optimization
re-runs) takes 1–3 hours. A hosted provider brings that down to minutes. Budget caps and early stopping
("two iterations without gain") bound the cost.
