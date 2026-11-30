"""Tool registry - the closed set of capabilities a generated agent may be given."""
from __future__ import annotations

from app.tools.base import Tool
from app.tools.builtin import CalculatorTool, CsvLookupTool, DateTimeTool, WeatherTool

REGISTRY: dict[str, Tool] = {t.name: t for t in (CsvLookupTool(), CalculatorTool(), WeatherTool(), DateTimeTool())}


def get_tool(name: str) -> Tool | None:
    return REGISTRY.get(name)


def registry_specs() -> list[dict]:
    return [t.spec() | {"requires_csv": t.requires_csv} for t in REGISTRY.values()]
