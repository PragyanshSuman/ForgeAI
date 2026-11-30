"""Robust JSON extraction for output from small models."""
from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_json(text: str) -> Any:
    """Parse the first JSON object/array in `text`.

    Handles code fences, leading prose, trailing commas and single trailing garbage.
    Raises ValueError if nothing parseable is found."""
    if text is None:
        raise ValueError("empty response")
    text = text.strip()
    candidates: list[str] = [text]
    candidates += [m.strip() for m in _FENCE.findall(text)]
    span = _balanced_span(text)
    if span:
        candidates.append(span)
    for cand in candidates:
        for variant in (cand, _strip_trailing_commas(cand)):
            try:
                return json.loads(variant)
            except (json.JSONDecodeError, TypeError):
                continue
    raise ValueError(f"no valid JSON found in model output: {text[:200]!r}")


def _strip_trailing_commas(s: str) -> str:
    return re.sub(r",\s*([}\]])", r"\1", s)


def _balanced_span(text: str) -> str | None:
    """Return the first balanced {...} or [...] block, respecting strings."""
    start = None
    stack: list[str] = []
    in_str = False
    esc = False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"' and start is not None:
            in_str = True
        elif ch in "{[":
            if start is None:
                start = i
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            if ch != stack[-1]:
                return None
            stack.pop()
            if not stack and start is not None:
                return text[start : i + 1]
    return None


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, default=str)
