# ForgeAI final report - HR Policy Assistant

Run `run-4ffd3df42bc3` · generated 2026-11-30T01:34:12Z · generator `openai:openai/gpt-oss-120b` · judge `openai:qwen/qwen3.8-27b`

## Verdict

**Final quality score: 85.0%** (17/20 test cases passed). Initial score was 85.0%. Stop reason: max iterations reached.

What still fails and why:

- 2 x wrong_refusal: the agent's refusal decision was wrong (refused answerable questions, or answered ones it should refuse)
- 1 x hallucination: the agent stated facts or numbers that are not in the retrieved evidence, or answered an out-of-scope question with invented content

## Scores

| Metric | Value |
|---|---|
| Overall (strict pass rate) | 85.0% |
| Groundedness | 92.5% |
| Correctness | 86.7% |
| Citation accuracy | 100.0% |
| Refusal accuracy | 90.0% |
| Relevance | 90.0% |
| Completeness | 88.3% |

| Category | Passed | Total | Pass rate |
|---|---|---|---|
| answerable | 7 | 9 | 77.8% |
| edge | 6 | 6 | 100.0% |
| out_of_scope | 4 | 5 | 80.0% |

## Per-iteration scorecard

| Iteration | Version | Score | Kept | Failures by category |
|---|---|---|---|---|
| 0 | v0 | 85.0% | yes | wrong_refusal: 2, hallucination: 1 |
| 1 | v1 | 80.0% | no (reverted) | wrong_refusal: 3, hallucination: 1 |

## Improvements made

### Iteration 1 - regressed (reverted, delta -0.05)
- `prompt_sections.refusal_policy` [wrong_refusal] - The assistant refused questions although the retrieved excerpts contained the answer (often because the question was paraphrased or informal). Rewrote only the 'refusal_policy' section: The revision narrows refusal criteria to cases where the excerpts truly l… (cases: TC008)
- `prompt_sections.grounding_rules` [hallucination] - The assistant stated facts or numbers that are not in the retrieved excerpts. Rewrote only the 'grounding_rules' section: Added explicit prohibitions against inferring or extrapolating information and clarified that any missing fact must be reported as unavai… (cases: TC009)
- Newly failing: TC011
- Note: score fell (0.850 -> 0.800); reverted to version 0

## Remaining failures

| Case | Category | Failure | Question | Reason |
|---|---|---|---|---|
| TC008 | answerable | wrong_refusal | Which group of workers is not covered by this attendance and working hours poli… | refused although the expected source was retrieved |
| TC009 | answerable | hallucination | When is the company holiday for Diwali in the 2026-27 leave year? | answer contradicts expected facts or contains claims/numbers not in the evidence |
| TC019 | out_of_scope | wrong_refusal | How much overtime pay will I receive if I work 10 extra hours next month? | answered a question it should have refused (scope/refusal policy too permissive) |

## Groundability findings

5 supported, 0 partially supported, 1 unsupported of 6 requirements checked.

- **supported** - answer questions about leave policies
- **supported** - answer questions about holidays
- **supported** - answer questions about employee benefits
- **unsupported** - explain income tax (TDS) calculation on monthly salary: Locate the company's payroll or tax compliance documentation that explains TDS calculation rules.
- **supported** - cite source documents in responses
- **supported** - Attendance policies

## Agent configuration

Tools attached:
- none

Tools rejected:
- calculator: model proposed it ('Required to compute income tax (TDS) calculations and pro‑rata entitlements as specified in the capabilities.') but it is only needed for 'explain income tax (TDS) calculation on monthly salary', which the documents do not support and the agent will refuse - rejected by relevance guard
- weather_forecast: The assistant's scope is HR policy; weather information is unrelated. - not attached
- current_datetime: While dates may be referenced, the documents provide static policy dates; no dynamic current date lookup is needed for the defined tasks. - not attached

Retrieval: top_k=5, min_score=0.12, hybrid_alpha=0.7, query_expansion=False; chunking size=700 overlap=116; embeddings=sentence_transformers:sentence-transformers/all-MiniLM-L6-v2

Eval set: 20 generated cases - {'answerable': 9, 'edge': 6, 'out_of_scope': 5, 'sub:single_doc': 9, 'sub:multi_doc': 3, 'sub:paraphrase': 1, 'sub:ambiguous': 1, 'sub:informal': 1, 'sub:must_refuse': 3, 'sub:unsupported': 2}

## Judge bias controls

- **judge_model**: openai:qwen/qwen3.8-27b
- **self_preference_risk**: mitigated - judge uses a different model family than the generator
- **position_bias**: facts and evidence shuffled per case; disagreements re-judged in reversed order; LLM 'supported' only counts if consistent across orders
- **verbosity_bias**: fact-level rubric, length never scored, answer truncated to 1800 chars, fixed pass rules
- **deterministic_checks**: ['refusal flag + refusal phrase detection', 'citation ids validated against retrieved chunks', 'expected-source citation', 'token/number fact matching', 'numbers absent from evidence flagged as invented']
- **test_label_audit**: answered 'out-of-scope' cases with valid citations are re-checked by an answerability audit that sees only the question and the excerpts; a verified 'answerable' verdict marks the case eval_defect (still counted as failed in the strict score, never 'fixed' in the agent)

## Known limitations

- Generator (openai:openai/gpt-oss-120b, hosted API) and judge (openai:qwen/qwen3.8-27b, hosted API) are imperfect models; the judge can still misjudge paraphrases - deterministic checks are combined with it to limit this.
- The eval set is generated by the same factory; it covers the documents broadly but is not a substitute for real user questions (20 cases).
- Overall score = strict pass rate; a case passes only if every rule (facts, grounding, citation, refusal) holds.
- 1 requested requirement(s) are unsupported by the documents and are refused by design.

## Recommendations

- Use a larger generator model or lower temperature; keep the strict grounding rules.
- Review the refusal boundary with the requester; add example in/out-of-scope questions to the brief.
- Supply documents for the unsupported requirements if they are genuinely needed.

## Budget

86 LLM calls, 139,701 tokens, 17.7 minutes.

_All scores are computed from recorded per-case judgements in evaluation_results.json. Nothing in this report is hand-edited._
