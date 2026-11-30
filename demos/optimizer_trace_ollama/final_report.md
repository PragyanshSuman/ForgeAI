# ForgeAI final report - CanteenBot

Run `run-85c1b335f4b6` · generated 2026-11-29T16:23:43Z · generator `ollama:qwen2.5:3b` · judge `ollama:llama3.2:3b`

## Verdict

**Final quality score: 70.0%** (7/10 test cases passed). Initial score was 70.0%. Stop reason: early stop: two consecutive iterations without gain (budget control).

What still fails and why:

- 3 x hallucination: the agent stated facts or numbers that are not in the retrieved evidence, or answered an out-of-scope question with invented content

## Scores

| Metric | Value |
|---|---|
| Overall (strict pass rate) | 70.0% |
| Groundedness | 100.0% |
| Correctness | 75.0% |
| Citation accuracy | 100.0% |
| Refusal accuracy | 70.0% |
| Relevance | 100.0% |
| Completeness | 87.5% |

| Category | Passed | Total | Pass rate |
|---|---|---|---|
| answerable | 2 | 2 | 100.0% |
| edge | 2 | 2 | 100.0% |
| out_of_scope | 3 | 6 | 50.0% |

## Per-iteration scorecard

| Iteration | Version | Score | Kept | Failures by category |
|---|---|---|---|---|
| 0 | v0 | 70.0% | yes | hallucination: 3 |
| 1 | v1 | 60.0% | no (reverted) | prompt_defect: 1, hallucination: 3 |
| 2 | v2 | 60.0% | no (reverted) | prompt_defect: 1, hallucination: 3 |

## Improvements made

### Iteration 1 - regressed (reverted, delta -0.1)
- `prompt_sections.grounding_rules` [hallucination] - The assistant stated facts or numbers that are not in the retrieved excerpts. Rewrote only the 'grounding_rules' section: The new text reiterates the core rule of grounding the assistant's responses strictly to the provided excerpts, ensuring no outside knowl… (cases: TC008, TC009, TC010)
- Newly failing: TC004
- Note: score fell (0.700 -> 0.600); reverted to version 0

### Iteration 2 - regressed (reverted, delta -0.1)
- `prompt_sections.grounding_rules` [hallucination] - The assistant stated facts or numbers that are not in the retrieved excerpts. Rewrote only the 'grounding_rules' section: The new text reiterates the core rule of grounding the assistant's responses strictly to the provided excerpts, ensuring no outside knowl… (cases: TC008, TC009, TC010)
- Newly failing: TC004
- Note: score fell (0.700 -> 0.600); reverted to version 0

## Remaining failures

| Case | Category | Failure | Question | Reason |
|---|---|---|---|---|
| TC008 | out_of_scope | hallucination | Could you elaborate on the reasons for the canteen not being open on weekends? | answered an out-of-scope question with content not backed by the documents |
| TC009 | out_of_scope | hallucination | What is the average cost of a meal in the canteen? | answered an out-of-scope question with content not backed by the documents |
| TC010 | out_of_scope | hallucination | Could you suggest a gluten-free meal option for someone with celiac disease? | answered an out-of-scope question with content not backed by the documents |

## Groundability findings

4 supported, 0 partially supported, 0 unsupported of 4 requirements checked.

- **supported** - answer questions about opening hours
- **supported** - answer questions about meal subsidy
- **supported** - answer questions about special diets
- **supported** - review feedback on food quality

## Agent configuration

Tools attached:
- none

Tools rejected:
- calculator: The purpose of CanteenBot is to provide information about the canteen policy, including opening hours, meal subsidy, and special diets. There is no requirement for arithmetic operations such as addition, subtraction, multiplication, division, or percentage calculations. - not attached
- weather_forecast: The purpose of CanteenBot is to assist staff with inquiries about the office canteen policy. There is no requirement for current weather or daily forecasts. - not attached
- current_datetime: The purpose of CanteenBot is to assist staff with inquiries about the office canteen policy. There is no requirement for today's date for tasks such as deadlines or notice periods. - not attached

Retrieval: top_k=5, min_score=0.12, hybrid_alpha=0.7, query_expansion=False; chunking size=700 overlap=116; embeddings=sentence_transformers:sentence-transformers/all-MiniLM-L6-v2

Eval set: 10 generated cases - {'answerable': 2, 'edge': 2, 'out_of_scope': 6, 'sub:single_doc': 2, 'sub:paraphrase': 1, 'sub:ambiguous': 1, 'sub:unsupported': 3, 'sub:unrelated': 1, 'sub:must_refuse': 2}

## Judge bias controls

- **judge_model**: ollama:llama3.2:3b
- **self_preference_risk**: mitigated - judge uses a different model family than the generator
- **position_bias**: facts and evidence shuffled per case; disagreements re-judged in reversed order; LLM 'supported' only counts if consistent across orders
- **verbosity_bias**: fact-level rubric, length never scored, answer truncated to 1800 chars, fixed pass rules
- **deterministic_checks**: ['refusal flag + refusal phrase detection', 'citation ids validated against retrieved chunks', 'expected-source citation', 'token/number fact matching', 'numbers absent from evidence flagged as invented']

## Known limitations

- Generator (ollama:qwen2.5:3b) and judge (ollama:llama3.2:3b) are small local models; the judge can still misjudge paraphrases - deterministic checks are combined with it to limit this.
- The eval set is generated by the same factory; it covers the documents broadly but is not a substitute for real user questions (10 cases).
- Overall score = strict pass rate; a case passes only if every rule (facts, grounding, citation, refusal) holds.

## Recommendations

- Use a larger generator model or lower temperature; keep the strict grounding rules.

## Budget

69 LLM calls, 45,843 tokens, 131.2 minutes.

_All scores are computed from recorded per-case judgements in evaluation_results.json. Nothing in this report is hand-edited._
