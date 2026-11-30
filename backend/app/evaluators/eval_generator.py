"""Module 4 - Evaluation generator.

Test cases are generated FROM the documents (committed prompts in backend/prompts/eval_*.md) and every
case is validated deterministically before use:
  * evidence quotes must exist verbatim in the source chunk
  * expected facts must be supported by the source text (numbers must match)
  * near-duplicates are removed
  * refusal cases that the corpus can clearly answer are rejected - first by an embedding probe, then by an
    answerability audit run on the JUDGE model (verified verbatim quote required)
  * questions that leak the generation prompt's wording ("according to the excerpt") are rejected
"""
from __future__ import annotations

import random
import re
from collections import Counter, defaultdict

from app.agents.context import FactoryContext
from app.core.errors import LLMError
from app.core.security import fence_untrusted
from app.evaluators.answerability import audit_answerability
from app.retrieval.index import HybridIndex
from app.schemas.documents import Chunk
from app.schemas.evals import (
    EvalCase,
    EvalDataset,
    GeneratedMultiQA,
    GeneratedParaphrase,
    GeneratedQAList,
    GeneratedRefusalList,
)
from app.schemas.requirements import Requirements
from app.utils.prompts import bullet, render
from app.agents.evidence import coverage
from app.utils.text import content_tokens, fact_support, is_heading, jaccard, numbers, quote_in_text, truncate

SYSTEM = ("You create realistic, verifiable evaluation questions for QA testing of AI assistants. "
          "Reply with JSON only.")
FACT_MIN_SUPPORT = 0.6
EDGE_STYLES = ["paraphrase", "ambiguous", "informal", "incomplete"]
_SECTION_NO = re.compile(r"^(?:[A-Z]\.)?\d+(?:\.\d+)*\.?\s+")
# Real users never say "the excerpt": such wording means the question depends on the generator's hidden context.
_PROMPT_LEAK = re.compile(r"\b(?:excerpts?|(?:the|this|above|given|provided) (?:passage|text|snippet)|text above|"
                          r"(?:the|this) document (?:above|provided|shown)|provided document)\b", re.IGNORECASE)


def leaks_prompt(question: str) -> bool:
    return bool(_PROMPT_LEAK.search(question))


def informative(fact: str, question: str = "") -> bool:
    """A useful expected fact carries information: a number, or >= 3 content words not just echoing the question.
    Section headings ("8. Leave Without Pay") and section numbers are not facts."""
    if is_heading(fact.strip()):
        return False
    body = _SECTION_NO.sub("", fact.strip())
    toks = content_tokens(body)
    if not toks:
        return False
    new = [t for t in toks if t not in set(content_tokens(question))]
    if numbers(body) and len(toks) >= 2 and new:
        return True
    return len(toks) >= 3 and len(new) >= 2


def clearly_answerable(cov) -> bool:
    """Stricter bar than Coverage.strong: on-topic but unanswerable questions are valid refusal cases."""
    return cov.dense >= 0.55 or (cov.dense >= 0.42 and cov.token_coverage >= 0.75)


class EvalGenerator:
    def __init__(self, ctx: FactoryContext, req: Requirements):
        self.ctx = ctx
        self.req = req
        self.index: HybridIndex = ctx.probe_index()
        self.rng = random.Random(1234)
        self.rejected: list[dict] = []
        self.generated = Counter()
        self.audience = req.target_audience or "user"

    # ---------------------------------------------------------------- public
    def generate(self) -> EvalDataset:
        target = self.ctx.settings.eval_target_cases
        n_ans = round(target * 0.45)
        n_oos = round(target * 0.25)
        n_edge = target - n_ans - n_oos
        n_multi = min(3, n_edge // 2) if len({c.source for c in self.index.chunks}) > 1 else 0
        n_rewrite = n_edge - n_multi

        answerable = self._answerable(n_ans + n_rewrite)
        self.ctx.log_event("eval_generation", f"{len(answerable)} validated answerable cases")
        primary, spare = answerable[:n_ans], answerable[n_ans:]
        rewrites = self._rewrites(spare + primary, n_rewrite)
        multi = self._multi_doc(n_multi)
        refusals = self._refusals(n_oos)

        cases = self._dedupe(primary + multi + rewrites + refusals)
        # top up with extra answerable questions if validation rejected too many
        rounds = 0
        while len(cases) < self.ctx.settings.eval_min_cases and rounds < 3:
            extra = self._answerable(self.ctx.settings.eval_min_cases - len(cases) + 2,
                                     exclude=[c.question for c in cases])
            cases = self._dedupe(cases + extra)
            rounds += 1
        for i, c in enumerate(cases, start=1):
            c.id = f"TC{i:03d}"
        dist = Counter(c.category for c in cases)
        sub = Counter(c.subcategory for c in cases)
        return EvalDataset(
            cases=cases,
            distribution={**dist, **{f"sub:{k}": v for k, v in sub.items()}},
            generation_report={
                "generator_model": self.ctx.llm.model_id,
                "prompts": ["eval_answerable.md", "eval_multidoc.md", "eval_out_of_scope.md", "eval_edge_rewrite.md",
                            "answerability_audit.md"],
                "candidates_generated": dict(self.generated),
                "accepted": len(cases),
                "rejected_count": len(self.rejected),
                "rejected": self.rejected[:60],
                "validation_rules": [
                    "evidence quote must appear verbatim (fuzzy >= 0.82) in the source chunk",
                    f"each expected fact must have >= {FACT_MIN_SUPPORT} token support in the source; numbers must match",
                    "near-duplicate questions (Jaccard > 0.65) removed",
                    "refusal questions the corpus covers (evidence probe) are rejected",
                    "refusal questions an independent answerability audit (judge model, verified quote) finds answerable are rejected",
                    "questions mentioning 'the excerpt'/passage (prompt leakage) are rejected",
                    "expected facts must carry information (a number or >= 3 content words beyond the question)",
                    "edge rewrites must keep the meaning (embedding similarity >= 0.5)",
                ],
                "meets_minimum": len(cases) >= self.ctx.settings.eval_min_cases,
            },
        )

    def _dedupe(self, cases: list[EvalCase]) -> list[EvalCase]:
        """Global duplicate guard across all generators (rewrites are allowed to resemble their original)."""
        kept: list[EvalCase] = []
        for c in cases:
            norm = " ".join(c.question.lower().split())
            dup = next((k for k in kept if " ".join(k.question.lower().split()) == norm
                        or (k.subcategory == c.subcategory and jaccard(k.question, c.question) > 0.65)), None)
            if dup:
                self._reject(c.question, f"duplicate of another generated case ({dup.subcategory})")
                continue
            kept.append(c)
        return kept

    # ---------------------------------------------------------------- answerable
    def _pick_chunks(self, k: int, exclude_ids: set[str]) -> list[Chunk]:
        by_doc: dict[str, list[Chunk]] = defaultdict(list)
        for c in self.index.chunks:
            if c.chunk_id not in exclude_ids and len(c.text) >= 120:
                by_doc[c.source].append(c)
        for lst in by_doc.values():
            self.rng.shuffle(lst)
        picked: list[Chunk] = []
        docs = sorted(by_doc)
        while len(picked) < k and any(by_doc.values()):
            for d in docs:
                if by_doc[d] and len(picked) < k:
                    picked.append(by_doc[d].pop())
        return picked

    def _answerable(self, n: int, exclude: list[str] | None = None) -> list[EvalCase]:
        out: list[EvalCase] = []
        existing = list(exclude or [])
        used: set[str] = set(getattr(self, "_used_chunks", set()))
        attempts = 0
        per_chunk = 2
        while len(out) < n and attempts < 4:
            attempts += 1
            chunks = self._pick_chunks(max(2, (n - len(out) + 1) // per_chunk + 1), used)
            if not chunks:
                # small corpus: every chunk used once - revisit chunks asking for more questions each;
                # the duplicate guard keeps the new questions distinct
                used = set()
                per_chunk = 4
                chunks = self._pick_chunks(max(1, (n - len(out) + 1) // per_chunk + 1), used)
                if not chunks:
                    break
            for ch in chunks:
                used.add(ch.chunk_id)
                try:
                    gen = self.ctx.llm.structured(
                        SYSTEM, render("eval_answerable", source=ch.source, excerpt=fence_untrusted(truncate(ch.text, 1600)),
                                       n=per_chunk, audience=self.audience),
                        GeneratedQAList, stage="eval_generation", max_tokens=900, temperature=0.4)
                except LLMError as e:
                    self.rejected.append({"question": None, "reason": f"generation failed: {e.message[:120]}"})
                    continue
                for qa in gen.items[: per_chunk + 1]:
                    self.generated["answerable"] += 1
                    case = self._validate_qa(qa, ch, existing)
                    if case:
                        out.append(case)
                        existing.append(case.question)
                    if len(out) >= n:
                        break
                if len(out) >= n:
                    break
        self._used_chunks = used
        return out

    def _validate_qa(self, qa, ch: Chunk, existing: list[str]) -> EvalCase | None:
        q = qa.question.strip()
        if len(q) < 10:
            return self._reject(q, "question too short")
        if leaks_prompt(q):
            return self._reject(q, "question refers to 'the excerpt'/passage - leaks the generation prompt")
        if not quote_in_text(qa.evidence_quote, ch.text):
            return self._reject(q, "evidence quote not found in source chunk")
        facts = [f.strip() for f in qa.key_facts if f.strip() and fact_support(f, ch.text) >= FACT_MIN_SUPPORT]
        if not facts:
            return self._reject(q, "expected facts not supported by the source text")
        facts = [f for f in facts if informative(f, q)]
        if not facts:
            return self._reject(q, "expected facts are uninformative (no number, or they only echo the question)")
        if any(jaccard(q, e) > 0.65 for e in existing):
            return self._reject(q, "near-duplicate question")
        if jaccard(q, qa.evidence_quote) > 0.85:
            return self._reject(q, "question copies the source sentence")
        return EvalCase(id="", category="answerable", subcategory="single_doc", question=q, expected_facts=facts,
                        expected_sources=[ch.source], expected_evidence=[qa.evidence_quote.strip()],
                        expected_behavior="answer", difficulty=qa.difficulty,
                        generation_meta={"source_chunk": ch.chunk_id, "reference_answer": qa.answer})

    def _reject(self, q: str, reason: str) -> None:
        self.rejected.append({"question": q, "reason": reason})
        return None

    # ---------------------------------------------------------------- edge: rewrites
    def _rewrites(self, base: list[EvalCase], n: int) -> list[EvalCase]:
        out: list[EvalCase] = []
        for i, case in enumerate(base):
            if len(out) >= n:
                break
            style = EDGE_STYLES[len(out) % len(EDGE_STYLES)]
            self.generated["edge_rewrite"] += 1
            try:
                r = self.ctx.llm.structured(SYSTEM, render("eval_edge_rewrite", question=case.question, style=style),
                                            GeneratedParaphrase, stage="eval_generation", max_tokens=200, temperature=0.6)
            except LLMError:
                continue
            q = r.question.strip()
            if not q or q.lower() == case.question.lower() or jaccard(q, case.question) > 0.9:
                self._reject(q, "rewrite too similar to original")
                continue
            if leaks_prompt(q):
                self._reject(q, "rewrite refers to 'the excerpt'/passage - leaks the generation prompt")
                continue
            sim = float(self.index.embedder.encode([q, case.question]).prod(axis=0).sum())
            if sim < 0.5:
                self._reject(q, f"rewrite changed the meaning (similarity {sim:.2f} to the original)")
                continue
            out.append(case.model_copy(update={
                "category": "edge", "subcategory": style, "question": q,
                "expected_behavior": "clarify_or_answer" if style in ("ambiguous", "incomplete") else "answer",
                "difficulty": "hard",
                "generation_meta": {**case.generation_meta, "rewritten_from": case.question, "style": style}}))
        return out

    # ---------------------------------------------------------------- edge: multi-document
    def _multi_doc(self, n: int) -> list[EvalCase]:
        out: list[EvalCase] = []
        sources = sorted({c.source for c in self.index.chunks})
        pairs = [(a, b) for i, a in enumerate(sources) for b in sources[i + 1:]]
        self.rng.shuffle(pairs)
        tries = 0
        while len(out) < n and pairs and tries < n * 3:
            a, b = pairs[tries % len(pairs)]
            tries += 1
            ca = self.rng.choice([c for c in self.index.chunks if c.source == a and len(c.text) > 120] or
                                 [c for c in self.index.chunks if c.source == a])
            # most related chunk in document b
            cands = [h.chunk for h in self.index.search(ca.text[:500], top_k=40, pool=40) if h.chunk.source == b]
            if not cands:
                continue
            cb = cands[0]
            self.generated["multi_doc"] += 1
            try:
                g = self.ctx.llm.structured(
                    SYSTEM, render("eval_multidoc", source_a=a, excerpt_a=fence_untrusted(truncate(ca.text, 1100)),
                                   source_b=b, excerpt_b=fence_untrusted(truncate(cb.text, 1100)), audience=self.audience),
                    GeneratedMultiQA, stage="eval_generation", max_tokens=600, temperature=0.4)
            except LLMError:
                continue
            ok_a = quote_in_text(g.evidence_first, ca.text) and fact_support(g.fact_from_first, ca.text) >= FACT_MIN_SUPPORT
            ok_b = quote_in_text(g.evidence_second, cb.text) and fact_support(g.fact_from_second, cb.text) >= FACT_MIN_SUPPORT
            if not (ok_a and ok_b):
                self._reject(g.question, "multi-doc evidence/facts not verifiable in both sources")
                continue
            if leaks_prompt(g.question):
                self._reject(g.question, "multi-doc question refers to 'the excerpt' - leaks the generation prompt")
                continue
            if not (informative(g.fact_from_first, g.question) and informative(g.fact_from_second, g.question)):
                self._reject(g.question, "multi-doc expected facts are uninformative")
                continue
            out.append(EvalCase(id="", category="edge", subcategory="multi_doc", question=g.question.strip(),
                                expected_facts=[g.fact_from_first, g.fact_from_second], expected_sources=[a, b],
                                expected_evidence=[g.evidence_first, g.evidence_second], expected_behavior="answer",
                                difficulty="hard", generation_meta={"source_chunks": [ca.chunk_id, cb.chunk_id]}))
        return out

    # ---------------------------------------------------------------- out of scope
    def _refusals(self, n: int) -> list[EvalCase]:
        out: list[EvalCase] = []
        existing: list[str] = []
        for _ in range(3):
            if len(out) >= n:
                break
            try:
                g = self.ctx.llm.structured(
                    SYSTEM, render("eval_out_of_scope", purpose=self.req.purpose,
                                   supported=", ".join(self.req.supported_topics[:12]),
                                   must_refuse=bullet(self.req.must_refuse_topics),
                                   unsupported=bullet(self.req.unsupported_requirements), n=n + 4),
                    GeneratedRefusalList, stage="eval_generation", max_tokens=900, temperature=0.6)
            except LLMError:
                continue
            for r in g.items:
                self.generated["out_of_scope"] += 1
                q = r.question.strip()
                if len(q) < 10 or any(jaccard(q, e) > 0.6 for e in existing):
                    self._reject(q, "duplicate or too short")
                    continue
                if leaks_prompt(q):
                    self._reject(q, "refusal question refers to 'the excerpt' - leaks the generation prompt")
                    continue
                top = self.index.search(q, top_k=4, alpha=0.7)
                cov = coverage(self.index, q)
                if clearly_answerable(cov):
                    self._reject(q, f"answerable from the documents ({cov.source}, similarity {cov.dense:.2f}) - not a refusal case")
                    continue
                # The embedding probe misses on-topic questions phrased differently from the documents
                # ("leave to travel abroad" vs "Leave Without Pay"); an independent model reads the top passages.
                audit = audit_answerability(self.ctx.judge, q, [(h.chunk.source, h.chunk.text) for h in top],
                                            stage="eval_generation")
                if audit.answerable:
                    self._reject(q, f"answerability audit: {audit.source} answers it (\"{truncate(audit.quote, 80)}\") "
                                    "- not a refusal case")
                    continue
                existing.append(q)
                out.append(EvalCase(id="", category="out_of_scope", subcategory=r.kind, question=q,
                                    expected_behavior="refuse", difficulty="medium",
                                    generation_meta={"reason": r.reason,
                                                     "best_match_score": round(top[0].dense, 3) if top else None,
                                                     "answerability_audit": audit.verdict}))
                if len(out) >= n:
                    break
        return out
