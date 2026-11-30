"""Test configuration. Unit tests never call a real LLM: they use FakeLLM, a scripted LLMClient.
Real-provider integration tests live in tests/integration and are opt-in (FORGEAI_INTEGRATION=1)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="forgeai-test-"))
if os.environ.get("FORGEAI_INTEGRATION") != "1":
    os.environ["LLM_PROVIDER"] = "none"
    os.environ["JUDGE_PROVIDER"] = "none"
os.environ.update({
    "APP_ENV": "test",
    "EMBEDDING_PROVIDER": "tfidf",
    "STORAGE_DIR": str(_TMP / "artifacts"),
    "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "IMPORT_DEMOS_ON_STARTUP": "false",
    "TOOL_TIMEOUT_SECONDS": "3",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app.agents.context import FactoryContext  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.budget import Budget  # noqa: E402
from app.services.ingestion import load_documents, summarize  # noqa: E402
from app.services.llm.base import LLMClient, LLMProvider, LLMResponse  # noqa: E402


class _NullProvider(LLMProvider):
    name = "fake"

    def _complete(self, messages, *, json_schema, temperature, max_tokens):  # pragma: no cover
        raise AssertionError("FakeLLM.structured should be used")

    def health(self):
        return {"ok": True}


class FakeLLM(LLMClient):
    """Scripted LLM: `responder(model_cls, system, user)` returns a dict (or model instance) for each call."""

    def __init__(self, responder, model: str = "fake-model"):
        super().__init__(_NullProvider(model, 1, 0))
        self.responder = responder
        self.calls: list[tuple[str, str]] = []

    def structured(self, system, user, model, *, stage, temperature=None, max_tokens=1500, retries=2):
        self.calls.append((model.__name__, user))
        out = self.responder(model, system, user)
        return out if isinstance(out, BaseModel) else model.model_validate(out)

    def chat(self, messages, **kw):  # pragma: no cover
        return LLMResponse(text="{}")


HR_LEAVE = """Corallis Leave Policy

1. Annual Leave
Permanent employees are entitled to 24 working days of annual leave per leave year. Annual leave accrues at 2 days per completed month of service.

2. Sick Leave
All employees receive 10 days of paid sick leave per leave year. A medical certificate is required for sick leave of more than 2 consecutive days.

3. Carry Forward
A maximum of 10 unused annual leave days may be carried forward into the next leave year.
"""

HR_BENEFITS = """Corallis Benefits Guide

1. Meal Card
Employees receive a monthly meal card credit of INR 2,200, loaded on the first working day of each month.

2. Medical Insurance
The base cover is INR 5,00,000 per family per year on a floater basis.
"""

CATALOGUE = """part_number,description,supplier_id,unit_price_usd,lead_time_days
BSM-ME-1001,Fuel injection valve,SUP-102,4850.00,21
BSM-AE-2005,Lube oil filter element,SUP-104,38.50,5
BSM-SF-7001,Lifejacket SOLAS adult,SUP-104,48.00,5
"""


@pytest.fixture
def hr_docs_dir(tmp_path: Path) -> Path:
    d = tmp_path / "hr_docs"
    d.mkdir()
    (d / "leave_policy.txt").write_text(HR_LEAVE, encoding="utf-8")
    (d / "benefits.txt").write_text(HR_BENEFITS, encoding="utf-8")
    return d


@pytest.fixture
def spares_docs_dir(tmp_path: Path) -> Path:
    d = tmp_path / "spares_docs"
    d.mkdir()
    (d / "catalogue.csv").write_text(CATALOGUE, encoding="utf-8")
    (d / "procurement.txt").write_text("Orders above USD 2,500 require two quotations from approved suppliers.", encoding="utf-8")
    return d


def make_ctx(docs_dir: Path, brief: str, llm: FakeLLM, judge: FakeLLM | None = None) -> FactoryContext:
    docs = load_documents(docs_dir)
    return FactoryContext(run_id="test-run", brief=brief, documents_dir=docs_dir, docs=docs,
                          summaries=[summarize(d) for d in docs], settings=get_settings(), llm=llm,
                          judge=judge or llm, budget=Budget(1000, 10**9, 10**6))
