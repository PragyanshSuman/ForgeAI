"""Load committed prompt templates from backend/prompts/*.md (string.Template `$var` syntax)."""
from __future__ import annotations

from functools import lru_cache
from string import Template

from app.config import BACKEND_DIR

PROMPTS_DIR = BACKEND_DIR / "prompts"


@lru_cache
def _template(name: str) -> Template:
    path = PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt template not found: {path}")
    return Template(path.read_text(encoding="utf-8"))


def render(name: str, **values: object) -> str:
    return _template(name).safe_substitute({k: str(v) for k, v in values.items()})


def bullet(items: list[str], empty: str = "(none)") -> str:
    return "\n".join(f"- {i}" for i in items) if items else empty
