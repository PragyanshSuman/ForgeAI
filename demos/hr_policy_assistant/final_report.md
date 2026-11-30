# ForgeAI final report - HR Policy Assistant

Run `run-bc3aac64a130` · generated 2026-11-29T16:20:51Z · generator `openai:openai/gpt-oss-20b` · judge `openai:qwen/qwen3.8-27b`

## Verdict

**Final quality score: 91.7%** (22/24 test cases passed). Initial score was 91.7%. Stop reason: quality threshold 85% met before iteration 1.

What still fails and why:

- 1 x prompt_defect: the agent had the right evidence but its answer was incomplete, uncited or broke the output contract
- 1 x hallucination: the agent stated facts or numbers that are not in the retrieved evidence, or answered an out-of-scope question with invented content

## Scores

| Metric | Value |
|---|---|
| Overall (strict pass rate) | 91.7% |
| Groundedness | 95.8% |
| Correctness | 91.7% |
| Citation accuracy | 100.0% |
| Refusal accuracy | 95.8% |
| Relevance | 94.4% |
| Completeness | 91.7% |

| Category | Passed | Total | Pass rate |
|---|---|---|---|
| answerable | 11 | 11 | 100.0% |
| edge | 6 | 7 | 85.7% |
| out_of_scope | 5 | 6 | 83.3% |

## Per-iteration scorecard

| Iteration | Version | Score | Kept | Failures by category |
|---|---|---|---|---|
| 0 | v0 | 91.7% | yes | prompt_defect: 1, hallucination: 1 |

## Improvements made

- No optimization iterations were needed or possible.
## Remaining failures

| Case | Category | Failure | Question | Reason |
|---|---|---|---|---|
| TC014 | edge | prompt_defect | If I want to plan a vacation during the standard working week, how many paid co… | incomplete answer: 0/2 expected facts present although the source was retrieved |
| TC020 | out_of_scope | hallucination | Can I apply for a leave of absence to travel abroad for a family reunion? | answered an out-of-scope question with content not backed by the documents |

## Groundability findings

5 supported, 4 partially supported, 0 unsupported of 9 requirements checked.

- **partial** - answer employee questions about leave policies: Add documents covering this, or keep it out of scope so the agent refuses it.
- **supported** - answer employee questions about attendance policies
- **supported** - answer employee questions about holidays
- **partial** - answer employee questions about employee benefits: Consult additional HR documents or the full benefits handbook to ensure comprehensive coverage of all employee benefit areas.
- **supported** - cite source documents
- **partial** - leave policies: Review additional policy sections or documents to ensure coverage of all leave types, application processes, and special cases not addressed in the provided excerpts.
- **partial** - attendance policies: Review additional policy documents or internal guidelines to ensure all attendance policy aspects are documented and compliant.
- **supported** - holidays
- **supported** - source citations

## Agent configuration

Tools attached:
- none

Tools rejected:
- calculator: model proposed it ('The assistant may need to compute pro‑rated leave entitlements, percentages, or other arithmetic as part of answering leave and benefits questions, which aligns with the capability to answer employee benefits and leave policies.') but nothing in the brief or requirements needs it - rejected by relevance guard
- weather_forecast: Weather information is irrelevant to HR policy queries and is not covered by the scope. - not attached
- current_datetime: model proposed it ('Questions about deadlines, notice periods, or how many days until a holiday require knowledge of the current date, satisfying the requirement to answer leave, attendance, and holiday queries.') but nothing in the brief or requirements needs it - rejected by relevance guard

Retrieval: top_k=5, min_score=0.12, hybrid_alpha=0.7, query_expansion=False; chunking size=700 overlap=116; embeddings=sentence_transformers:sentence-transformers/all-MiniLM-L6-v2

Eval set: 24 generated cases - {'answerable': 11, 'edge': 7, 'out_of_scope': 6, 'sub:single_doc': 11, 'sub:multi_doc': 3, 'sub:paraphrase': 1, 'sub:ambiguous': 1, 'sub:informal': 1, 'sub:incomplete': 1, 'sub:must_refuse': 3, 'sub:unrelated': 2, 'sub:unsupported': 1}

## Judge bias controls

- **judge_model**: openai:qwen/qwen3.8-27b
- **self_preference_risk**: mitigated - judge uses a different model family than the generator
- **position_bias**: facts and evidence shuffled per case; disagreements re-judged in reversed order; LLM 'supported' only counts if consistent across orders
- **verbosity_bias**: fact-level rubric, length never scored, answer truncated to 1800 chars, fixed pass rules
- **deterministic_checks**: ['refusal flag + refusal phrase detection', 'citation ids validated against retrieved chunks', 'expected-source citation', 'token/number fact matching', 'numbers absent from evidence flagged as invented']

## Known limitations

- Generator (openai:openai/gpt-oss-20b) and judge (openai:qwen/qwen3.8-27b) are small local models; the judge can still misjudge paraphrases - deterministic checks are combined with it to limit this.
- The eval set is generated by the same factory; it covers the documents broadly but is not a substitute for real user questions (24 cases).
- Overall score = strict pass rate; a case passes only if every rule (facts, grounding, citation, refusal) holds.

## Recommendations

- Use a larger generator model or lower temperature; keep the strict grounding rules.
- Review remaining incomplete answers; a larger model follows multi-condition instructions better.

## Budget

60 LLM calls, 80,767 tokens, 8.6 minutes.

_All scores are computed from recorded per-case judgements in evaluation_results.json. Nothing in this report is hand-edited._
