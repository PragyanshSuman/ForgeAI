"""The four built-in tools: csv_lookup, calculator, weather_forecast (Open-Meteo), current_datetime."""
from __future__ import annotations

import ast
import math
import operator
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import pandas as pd
from pydantic import BaseModel, Field

from app.config import get_settings
from app.core.errors import ToolError
from app.core.security import safe_filename
from app.tools.base import Tool, ToolContext

# --------------------------------------------------------------------------- csv_lookup


class CsvLookupArgs(BaseModel):
    query: str = Field("", description="free-text terms that must all appear in a row, e.g. 'fuel injector MAN'")
    column: str | None = Field(None, description="optional column to filter on")
    value: str | None = Field(None, description="value the column must contain (case-insensitive)")
    file: str | None = Field(None, description="CSV filename; defaults to the first CSV attached")
    limit: int = Field(8, ge=1, le=25)


class CsvLookupTool(Tool):
    name = "csv_lookup"
    description = "Exact filtering over tabular CSV documents (catalogues, price lists, inventories)."
    when_to_use = "Precise lookups by part number, column value or attribute in a CSV table."
    relevance_keywords = ("catalog", "catalogue", "csv", "table", "inventory", "part", "parts", "sku", "price",
                          "spreadsheet", "list of", "lookup", "look up", "search", "product", "item", "stock")
    requires_csv = True
    Args = CsvLookupArgs

    def run(self, args: CsvLookupArgs, ctx: ToolContext) -> Any:
        if ctx.documents_dir is None:
            raise ToolError("no document folder available")
        files = sorted(ctx.documents_dir.glob("*.csv"))
        allowed = set(ctx.config.get("files") or [f.name for f in files])
        files = [f for f in files if f.name in allowed]
        if not files:
            raise ToolError("no CSV files attached to this agent")
        if args.file:
            want = safe_filename(args.file)
            files = [f for f in files if f.name == want] or files
        f = files[0]
        df = pd.read_csv(f, dtype=str, keep_default_na=False)
        mask = pd.Series(True, index=df.index)
        if args.column and args.value is not None:
            col = next((c for c in df.columns if c.lower() == args.column.lower()), None)
            if col is None:
                return {"file": f.name, "error": f"unknown column '{args.column}'", "columns": list(df.columns)}
            mask &= df[col].str.contains(args.value, case=False, regex=False)
        terms = [t for t in args.query.lower().split() if len(t) > 1]
        if terms:
            joined = df.astype(str).agg(" | ".join, axis=1).str.lower()
            for t in terms:
                mask &= joined.str.contains(t, regex=False)
        rows = df[mask].head(args.limit)
        return {"file": f.name, "matches": int(mask.sum()), "rows": rows.to_dict(orient="records"),
                "columns": list(df.columns)}


# --------------------------------------------------------------------------- calculator

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.Pow: operator.pow, ast.FloorDiv: operator.floordiv}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"round": round, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "ceil": math.ceil,
          "floor": math.floor, "sum": lambda *a: sum(a)}


def safe_eval(expr: str) -> float:
    if len(expr) > 300:
        raise ToolError("expression too long")
    import re

    cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", expr).replace("^", "**")  # 1,250.50 -> 1250.50
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as e:
        raise ToolError(f"invalid expression: {e.msg}") from e

    def ev(n: ast.AST) -> float:
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            l, r = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(r) > 12:
                raise ToolError("exponent too large")
            return _BIN[type(n.op)](l, r)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
            return _UN[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ToolError(f"unsupported expression element: {type(n).__name__}")

    return ev(tree)


class CalculatorArgs(BaseModel):
    expression: str = Field(..., description="arithmetic only, e.g. '12 * 450.5 * 1.18' or 'round(30/12*7, 1)'")


class CalculatorTool(Tool):
    name = "calculator"
    description = "Safe arithmetic evaluator (+ - * / ** %, round, min, max, sqrt). No code execution."
    when_to_use = "Totals, unit-price x quantity, pro-rata entitlements, percentages, conversions."
    relevance_keywords = ("calculate", "calculation", "compute", "total", "cost", "price", "quantity", "sum",
                          "percentage", "percent", "pro-rata", "prorata", "pro rata", "accrue", "accrual",
                          "estimate", "budget", "amount", "how many days", "convert", "conversion")
    Args = CalculatorArgs

    def run(self, args: CalculatorArgs, ctx: ToolContext) -> Any:
        value = safe_eval(args.expression)
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            raise ToolError("result is not a finite number")
        return {"expression": args.expression, "result": round(value, 6) if isinstance(value, float) else value}


# --------------------------------------------------------------------------- weather


class WeatherArgs(BaseModel):
    location: str = Field(..., min_length=2, max_length=80, description="city or port name, e.g. 'Rotterdam'")
    days: int = Field(3, ge=1, le=7)


class WeatherTool(Tool):
    name = "weather_forecast"
    description = "Current weather and daily forecast for a named place via the keyless Open-Meteo API."
    when_to_use = "Only when users need live weather/sea conditions for a location (voyage, port, field work)."
    relevance_keywords = ("weather", "forecast", "temperature", "wind", "rain", "storm", "sea state",
                          "climate conditions", "meteo")
    Args = WeatherArgs

    def run(self, args: WeatherArgs, ctx: ToolContext) -> Any:
        s = get_settings()
        with httpx.Client(timeout=s.tool_timeout_seconds - 1) as client:
            g = client.get(s.open_meteo_geocode_url, params={"name": args.location, "count": 1})
            g.raise_for_status()
            res = (g.json().get("results") or [])
            if not res:
                return {"error": f"location '{args.location}' not found"}
            loc = res[0]
            f = client.get(s.open_meteo_base_url, params={
                "latitude": loc["latitude"], "longitude": loc["longitude"], "forecast_days": args.days,
                "current": "temperature_2m,wind_speed_10m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
                "timezone": "auto"})
            f.raise_for_status()
            data = f.json()
        return {"location": f"{loc.get('name')}, {loc.get('country', '')}".strip(", "),
                "current": data.get("current"), "daily": data.get("daily")}


# --------------------------------------------------------------------------- datetime


class DateTimeArgs(BaseModel):
    timezone: str = Field("UTC", description="IANA timezone, e.g. 'Asia/Kolkata'")
    add_days: int = Field(0, ge=-3650, le=3650, description="optional offset in days from today")


class DateTimeTool(Tool):
    name = "current_datetime"
    description = "Returns the current date/time (optionally offset by N days) in a timezone."
    when_to_use = "Questions that depend on today's date: deadlines, notice periods, 'how many days until'."
    relevance_keywords = ("today", "current date", "date", "deadline", "days until", "notice period", "due",
                          "schedule", "upcoming", "this year", "calendar", "expiry", "expire", "lead time")
    Args = DateTimeArgs

    def run(self, args: DateTimeArgs, ctx: ToolContext) -> Any:
        try:
            tz = ZoneInfo(args.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            tz = timezone.utc
        now = datetime.now(tz) + timedelta(days=args.add_days)
        return {"iso": now.isoformat(timespec="seconds"), "date": now.date().isoformat(),
                "weekday": now.strftime("%A"), "timezone": str(tz)}
