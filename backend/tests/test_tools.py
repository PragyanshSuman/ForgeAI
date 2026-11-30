import time

import pytest

from app.core.errors import ToolError
from app.tools.base import Tool, ToolContext
from app.tools.builtin import CalculatorTool, CsvLookupTool, DateTimeTool, WeatherTool, safe_eval
from app.tools.registry import REGISTRY, registry_specs


def test_registry_has_four_tools():
    assert set(REGISTRY) == {"csv_lookup", "calculator", "weather_forecast", "current_datetime"}
    assert all("parameters" in s for s in registry_specs())


def test_calculator_safe():
    assert safe_eval("12 * 450.5") == 5406.0
    assert safe_eval("round(30/12*7, 1)") == 17.5
    assert safe_eval("1,250.50 * 2") == 2501.0
    for bad in ("__import__('os').system('dir')", "open('x')", "[x for x in range(9)]", "2**999999", "a+1"):
        with pytest.raises(ToolError):
            safe_eval(bad)
    rec = CalculatorTool().execute({"expression": "2+"}, ToolContext())
    assert not rec.ok and "invalid" in rec.error


def test_tool_argument_validation():
    rec = CalculatorTool().execute({"wrong": 1}, ToolContext())
    assert not rec.ok and "invalid arguments" in rec.error


def test_csv_lookup(spares_docs_dir):
    t = CsvLookupTool()
    ctx = ToolContext(spares_docs_dir, {"files": ["catalogue.csv"]})
    r = t.execute({"query": "lube oil"}, ctx)
    assert r.ok and r.result["matches"] == 1 and r.result["rows"][0]["part_number"] == "BSM-AE-2005"
    r = t.execute({"column": "supplier_id", "value": "SUP-104"}, ctx)
    assert r.result["matches"] == 2
    r = t.execute({"column": "nope", "value": "x"}, ctx)
    assert "unknown column" in r.result["error"]
    # path traversal in file name is neutralised
    r = t.execute({"file": "../../secrets.csv", "query": "valve"}, ctx)
    assert r.ok and r.result["file"] == "catalogue.csv"


def test_datetime_tool():
    r = DateTimeTool().execute({"timezone": "Asia/Kolkata", "add_days": 1}, ToolContext())
    assert r.ok and r.result["timezone"] == "Asia/Kolkata" and len(r.result["date"]) == 10
    r = DateTimeTool().execute({"timezone": "Not/AZone"}, ToolContext())
    assert r.ok and r.result["timezone"] == "UTC"


def test_weather_tool_handles_network_errors(monkeypatch):
    import httpx

    def boom(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.Client, "get", boom)
    r = WeatherTool().execute({"location": "Rotterdam"}, ToolContext())
    assert not r.ok and "ConnectError" in r.error


def test_tool_timeout():
    from pydantic import BaseModel

    class SlowArgs(BaseModel):
        pass

    class Slow(Tool):
        name = "slow"
        description = when_to_use = "x"
        relevance_keywords = ()
        Args = SlowArgs

        def run(self, args, ctx):
            time.sleep(2)

    r = Slow().execute({}, ToolContext(), timeout=0.2)
    assert not r.ok and "timed out" in r.error
