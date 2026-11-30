"""Targeted fix strategies, one per failure category. Each strategy edits ONLY the part of the agent
definition responsible for the failure (a retrieval parameter or a single prompt section), never
regenerates the agent."""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from app.agents import templates
from app.core.errors import LLMError
from app.retrieval.index import get_index
from app.schemas.agent import AgentDefinition
from app.schemas.documents import ParsedDocument
from app.schemas.evals import CaseResult, Change, EvalCase, SectionPatchLLM
from app.services.llm.base import LLMClient
from app.utils.prompts import render
from app.utils.text import jaccard, normalize, numbers, quote_in_text, truncate

log = logging.getLogger("forgeai.optimizer")

# Non-negotiable template rules (grounding, prompt-injection defence, citation integrity). A rewrite may rephrase or
# strengthen a section, but any of these lines it drops is restored verbatim - a small model "tidying up" a section
# must never be able to delete the injection defence.
PROTECTED_LINES = {
    "grounding_rules": [ln.strip() for ln in templates.GROUNDING_RULES.splitlines() if ln.strip()],
    "citation_rules": [ln.strip() for ln in templates.CITATION_RULES.splitlines() if ln.strip()],
}


def restore_protected(section: str, before: str, after: str) -> tuple[str, list[str]]:
    """Re-append protected lines that were present before the patch but are missing after it."""
    restored = [ln for ln in PROTECTED_LINES.get(section, [])
                if quote_in_text(ln, before) and not quote_in_text(ln, after)]
    if restored:
        after = after.rstrip() + "\n" + "\n".join(restored)
    return after, restored

FALLBACK_RULES = {
    "grounding_rules": "- Before answering, check that every sentence you write is directly supported by an excerpt; "
                       "remove anything that is not.\n- If the excerpts only partly answer the question, answer that part "
                       "and say the rest is not covered by the documents.\n- If no excerpt explicitly answers the question, refuse.",
    "citation_rules": "- Every non-refused answer MUST list at least one excerpt id in citations.\n- Cite the excerpt that "
                      "contains each number, limit or condition you state.",
    "domain_guidance": "- Include every condition, number, limit and exception the relevant excerpt states for the question; "
                       "do not summarise them away.\n- When a question touches two topics, answer both parts and cite both excerpts.",
    "refusal_policy:over": "- Do not refuse when an excerpt addresses the question, even if the user's wording differs from "
                           "the documents (synonyms, informal phrasing, typos, fragments). Refuse only when no excerpt is relevant.",
    "refusal_policy:under": "- Refuse when the excerpts do not explicitly contain the answer, even if the topic sounds related. "
                            "Never answer from general knowledge or assumptions.",
}

SECTION_DIAGNOSIS = {
    "grounding_rules": "The assistant stated facts or numbers that are not in the retrieved excerpts.",
    "citation_rules": "The assistant answered without citing the excerpt ids that support its answer.",
    "domain_guidance": "The assistant retrieved the right passage but left out required facts, numbers or conditions.",
    "refusal_policy:over": "The assistant refused questions although the retrieved excerpts contained the answer "
                           "(often because the question was paraphrased or informal).",
    "refusal_policy:under": "The assistant answered questions that are outside its documents instead of refusing.",
}


@dataclass
class FixContext:
    definition: AgentDefinition
    dataset: list[EvalCase]
    failures: list[CaseResult]
    docs: list[ParsedDocument]
    llm: LLMClient
    attempted: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------- leak guard
def leak_violations(new_text: str, old_text: str, cases: list[EvalCase]) -> list[str]:
    """Reject prompt patches that smuggle eval answers into the prompt (overfitting to the test set)."""
    issues = []
    new_n, old_n = normalize(new_text), normalize(old_text)
    new_nums = numbers(new_text) - numbers(old_text)
    for c in cases:
        for f in c.expected_facts:
            fn = normalize(f)
            if len(fn) > 12 and fn in new_n and fn not in old_n:
                issues.append(f"contains expected fact of {c.id}: '{truncate(f, 60)}'")
            leaked = (numbers(f) & new_nums) - {"1", "2", "0"}
            if leaked:
                issues.append(f"introduces number(s) {sorted(leaked)} from expected facts of {c.id}")
        for sent in re.split(r"[.\n]", new_text):
            if len(sent) > 25 and jaccard(sent, c.question) >= 0.6:
                issues.append(f"copies test question {c.id}")
                break
    return sorted(set(issues))[:5]


# ---------------------------------------------------------------------------- prompt section patch
def patch_section(fx: FixContext, defn: AgentDefinition, key: str, category: str,
                  examples: list[CaseResult]) -> Change | None:
    """First attempt on a section: LLM rewrite (guarded). If that was already tried - and therefore reverted or
    insufficient - append the deterministic targeted rule instead of re-rolling the same LLM fix. Returns None when
    both have been tried, so the loop can stop instead of repeating itself."""
    section = key.split(":")[0]
    current = defn.prompt_sections[section]
    tried_llm, tried_rule = f"patch:{key}" in fx.attempted, f"patch:{key}:rule" in fx.attempted
    addressed = [r.case_id for r in examples]
    if tried_llm:
        if tried_rule or FALLBACK_RULES[key] in current:
            return None
        fx.attempted.add(f"patch:{key}:rule")
        new_text = current.rstrip() + "\n" + FALLBACK_RULES[key]
        defn.prompt_sections[section] = new_text
        return Change(target=f"prompt_sections.{section}", category=category, before=current, after=new_text,
                      reason=f"{SECTION_DIAGNOSIS.get(key, '')} An LLM rewrite of this section was already tried; "
                             "appended a deterministic targeted rule instead of re-rolling it.",
                      addressed_cases=addressed)
    fx.attempted.add(f"patch:{key}")
    ex_lines = []
    for r in examples[:4]:
        what = r.failure_reason or ""
        claims = r.checks.get("unsupported_claims") or []
        if claims:
            what += f"; unsupported claims: {claims[:2]}"
        ex_lines.append(f"- \"{truncate(r.question, 140)}\" -> {truncate(what, 220)}")
    prompt = render("optimizer_patch_section", section=section, current=current, category=category,
                    diagnosis=SECTION_DIAGNOSIS.get(key, ""), examples="\n".join(ex_lines))
    rejection = None
    restored: list[str] = []
    new_text = None
    explanation = ""
    try:
        patch = fx.llm.structured("You are a careful prompt engineer making minimal, general fixes. Reply with JSON only.",
                                  prompt, SectionPatchLLM, stage="optimizer", max_tokens=600, retries=1)
        candidate = patch.new_text.strip()
        explanation = patch.explanation
        issues = leak_violations(candidate, current, fx.dataset)
        if len(candidate) < 40:
            rejection = "patch too short"
        elif len(candidate) > 2200:
            rejection = "patch too long"
        elif issues:
            rejection = "leak guard: " + "; ".join(issues)
        elif section == "grounding_rules" and "excerpt" not in candidate.lower() and "document" not in candidate.lower():
            rejection = "patch dropped the core grounding requirement"
        else:
            new_text, restored = restore_protected(section, current, candidate)
    except LLMError as e:
        rejection = f"LLM patch failed: {e.message[:120]}"
    if new_text is None:
        # deterministic fallback: append a targeted rule
        fx.attempted.add(f"patch:{key}:rule")
        new_text = current.rstrip() + "\n" + FALLBACK_RULES[key]
        reason = f"{SECTION_DIAGNOSIS.get(key, '')} LLM rewrite rejected ({rejection}); appended a deterministic targeted rule."
    else:
        reason = f"{SECTION_DIAGNOSIS.get(key, '')} Rewrote only the '{section}' section: {truncate(explanation, 300)}"
        if restored:
            reason += f" The rewrite dropped {len(restored)} protected rule(s); restored verbatim: " + \
                      "; ".join(truncate(r, 70) for r in restored)
    defn.prompt_sections[section] = new_text
    return Change(target=f"prompt_sections.{section}", category=category, before=current, after=new_text,
                  reason=reason, addressed_cases=addressed, rejected=False,
                  rejection_reason=rejection)


# ---------------------------------------------------------------------------- category strategies
def fix_retrieval(fx: FixContext, defn: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
    cases = {c.id: c for c in fx.dataset}
    r = defn.retrieval
    empty = [f for f in fails if (f.response.refusal_reason or "").startswith("No relevant passages")]
    idx = get_index(fx.docs, defn.chunking, defn.embedding)
    ranks = []
    for f in fails:
        c = cases.get(f.case_id)
        if c and c.expected_sources:
            ranks.append(idx.rank_of_source(c.question, c.expected_sources, r.hybrid_alpha, depth=30))
    near = sum(1 for k in ranks if k is not None and r.top_k < k <= r.top_k + 6)
    far = sum(1 for k in ranks if k is None or k > r.top_k + 6)
    diag = f"expected-source ranks under current config: {ranks}"
    ids = [f.case_id for f in fails]
    changes: list[Change] = []

    def change(target, before, after, why):
        changes.append(Change(target=target, category="retrieval_miss", before=before, after=after,
                              reason=f"{why} ({diag})", addressed_cases=ids))

    ladder = []
    if empty and r.min_score > 0.02:
        ladder.append("lower_min_score")
    if near >= max(1, far) and r.top_k < 10:
        ladder.append("increase_top_k")
    ladder += ["more_lexical", "smaller_chunks", "increase_top_k", "lower_min_score"]
    for step in ladder:
        if f"retrieval:{step}" in fx.attempted:
            continue
        if step == "lower_min_score" and r.min_score > 0.02:
            new = round(max(0.0, r.min_score - 0.06), 2)
            change("retrieval.min_score", r.min_score, new, f"{len(empty)} case(s) refused because no passage passed the score threshold")
            r.min_score = new
        elif step == "increase_top_k" and r.top_k < 10:
            new = min(10, r.top_k + 3)
            change("retrieval.top_k", r.top_k, new, f"{near} missed case(s) had the right source just below the top-k cut-off")
            r.top_k = new
            mc = min(12000, max(r.max_context_chars, int(new * defn.chunking.chunk_size * 1.15)))
            if mc != r.max_context_chars:
                change("retrieval.max_context_chars", r.max_context_chars, mc, "context budget raised to fit the larger top-k")
                r.max_context_chars = mc
        elif step == "more_lexical" and (r.hybrid_alpha > 0.35 or not r.query_expansion):
            new = round(max(0.3, r.hybrid_alpha - 0.2), 2)
            if new != r.hybrid_alpha:
                change("retrieval.hybrid_alpha", r.hybrid_alpha, new, "dense search missed the source; give exact-term (BM25) matching more weight")
                r.hybrid_alpha = new
            if not r.query_expansion:
                change("retrieval.query_expansion", False, True, "add a keyword-only retrieval pass to catch paraphrased questions")
                r.query_expansion = True
        elif step == "smaller_chunks" and defn.chunking.chunk_size > 450:
            new = max(400, int(defn.chunking.chunk_size * 0.7))
            change("chunking.chunk_size", defn.chunking.chunk_size, new, "relevant facts were diluted in large chunks; use smaller, more focused chunks")
            ov = new // 5
            change("chunking.chunk_overlap", defn.chunking.chunk_overlap, ov, "overlap rescaled to the new chunk size")
            defn.chunking.chunk_size, defn.chunking.chunk_overlap = new, ov
        else:
            continue
        fx.attempted.add(f"retrieval:{step}")
        if changes:
            break
    return changes


def fix_hallucination(fx: FixContext, defn: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
    """Two different defects share this label. Answering an out-of-scope question with invented content is a
    scope problem -> tighten the refusal policy. Inventing facts inside an in-scope answer -> grounding rules."""
    under = [f for f in fails if f.checks.get("refusal_direction") == "under_refusal"]
    inscope = [f for f in fails if f not in under]
    changes = []
    if under:
        changes.append(patch_section(fx, defn, "refusal_policy:under", "hallucination", under))
    if inscope:
        changes.append(patch_section(fx, defn, "grounding_rules", "hallucination", inscope))
    return [c for c in changes if c]


def fix_prompt_defect(fx: FixContext, defn: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
    contract = [f for f in fails if "contract" in (f.failure_reason or "")]
    cite = [f for f in fails if "cited" in (f.failure_reason or "")]
    incomplete = [f for f in fails if f not in contract and f not in cite]
    changes = []
    if contract:
        before = defn.prompt_sections["output_format"]
        after = templates.OUTPUT_FORMAT + "\nOutput the JSON object only: no markdown fences, no text before or after it."
        if before != after:
            defn.prompt_sections["output_format"] = after
            changes.append(Change(target="prompt_sections.output_format", category="prompt_defect", before=before, after=after,
                                  reason="agent replies violated the JSON output contract; restored the canonical format with a stricter instruction",
                                  addressed_cases=[f.case_id for f in contract]))
    if cite:
        changes.append(patch_section(fx, defn, "citation_rules", "prompt_defect", cite))
    if incomplete:
        changes.append(patch_section(fx, defn, "domain_guidance", "prompt_defect", incomplete))
    return [c for c in changes if c]


def fix_wrong_refusal(fx: FixContext, defn: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
    over = [f for f in fails if f.checks.get("refusal_direction") == "over_refusal"]
    under = [f for f in fails if f.checks.get("refusal_direction") == "under_refusal"]
    group, key = (over, "refusal_policy:over") if len(over) >= len(under) else (under, "refusal_policy:under")
    change = patch_section(fx, defn, key, "wrong_refusal", group)
    return [change] if change else []


STRATEGIES = {
    "retrieval_miss": fix_retrieval,
    "hallucination": fix_hallucination,
    "prompt_defect": fix_prompt_defect,
    "wrong_refusal": fix_wrong_refusal,
}


def root_cause_summary(fails: list[CaseResult]) -> list[str]:
    out = []
    by = Counter(f.failure_category for f in fails)
    for cat, n in by.most_common():
        reasons = Counter(truncate(f.failure_reason or "", 90) for f in fails if f.failure_category == cat)
        top = "; ".join(f"{r} (x{k})" for r, k in reasons.most_common(2))
        out.append(f"{cat}: {n} case(s) - {top}")
    return out
