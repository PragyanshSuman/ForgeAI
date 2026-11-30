"""Render the LLM-synthesized demo sources (demos/sources/<demo>/*.md|csv) into the input document
folders used for the factory runs (demos/inputs/<demo>/documents/) as real PDF / DOCX / CSV files.

Run from the repo root with the backend virtualenv:
    backend\\.venv\\Scripts\\python demos\\scripts\\build_documents.py
"""
from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

import docx
import fitz  # PyMuPDF

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "sources"
INPUTS = ROOT / "inputs"

# which output format each source document becomes
FORMATS = {
    "hr_policy_assistant": {"leave_policy.md": "pdf", "attendance_and_working_hours.md": "docx",
                            "holidays_and_benefits.md": "pdf"},
    "ship_spares_assistant": {"supplier_profiles.md": "pdf", "procurement_procedure.md": "docx",
                              "spare_parts_catalogue.csv": "csv"},
}

CSS = """
body { font-family: sans-serif; font-size: 10pt; line-height: 1.35; }
h1 { font-size: 16pt; color: #0b2545; margin-bottom: 4pt; }
h2 { font-size: 12.5pt; color: #13315c; margin-top: 12pt; }
h3 { font-size: 11pt; color: #134074; margin-top: 8pt; }
table { border-collapse: collapse; margin: 6pt 0; }
td, th { border: 0.5pt solid #888; padding: 3pt 5pt; font-size: 9pt; }
th { background-color: #e8eef7; }
"""


def inline(text: str) -> str:
    t = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)


def md_to_html(md: str) -> str:
    out, in_list, table = [], False, []

    def flush_table():
        nonlocal table
        if table:
            rows = [r for r in table if not set(r.replace("|", "").strip()) <= set("-: ")]
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            h = "".join(f"<th>{inline(c)}</th>" for c in cells[0])
            body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in cells[1:])
            out.append(f"<table><tr>{h}</tr>{body}</table>")
            table = []

    for line in md.splitlines():
        s = line.rstrip()
        if s.startswith("|"):
            table.append(s)
            continue
        flush_table()
        if in_list and not s.startswith("- "):
            out.append("</ul>")
            in_list = False
        if s.startswith("### "):
            out.append(f"<h3>{inline(s[4:])}</h3>")
        elif s.startswith("## "):
            out.append(f"<h2>{inline(s[3:])}</h2>")
        elif s.startswith("# "):
            out.append(f"<h1>{inline(s[2:])}</h1>")
        elif s.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(s[2:])}</li>")
        elif s:
            out.append(f"<p>{inline(s)}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def write_pdf(md: str, dest: Path) -> None:
    story = fitz.Story(html=md_to_html(md), user_css=CSS)
    writer = fitz.DocumentWriter(str(dest))
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (54, 54, -54, -54)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()


def write_docx(md: str, dest: Path) -> None:
    d = docx.Document()
    table_rows: list[str] = []

    def flush():
        nonlocal table_rows
        rows = [r for r in table_rows if not set(r.replace("|", "").strip()) <= set("-: ")]
        if rows:
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            t = d.add_table(rows=len(cells), cols=len(cells[0]))
            t.style = "Table Grid"
            for i, r in enumerate(cells):
                for j, c in enumerate(r):
                    t.cell(i, j).text = c.replace("**", "")
        table_rows = []

    for line in md.splitlines():
        s = line.rstrip()
        if s.startswith("|"):
            table_rows.append(s)
            continue
        flush()
        if s.startswith("### "):
            d.add_heading(s[4:], level=3)
        elif s.startswith("## "):
            d.add_heading(s[3:], level=2)
        elif s.startswith("# "):
            d.add_heading(s[2:], level=1)
        elif s.startswith("- "):
            d.add_paragraph(s[2:].replace("**", ""), style="List Bullet")
        elif s:
            d.add_paragraph(s.replace("**", ""))
    flush()
    d.save(str(dest))


def main() -> None:
    for demo, mapping in FORMATS.items():
        out_dir = INPUTS / demo / "documents"
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True)
        for src_name, fmt in mapping.items():
            src = SOURCES / demo / src_name
            stem = src.stem
            if fmt == "csv":
                shutil.copy(src, out_dir / src.name)
            elif fmt == "pdf":
                write_pdf(src.read_text(encoding="utf-8"), out_dir / f"{stem}.pdf")
            else:
                write_docx(src.read_text(encoding="utf-8"), out_dir / f"{stem}.docx")
        brief = SOURCES / demo / "brief.txt"
        shutil.copy(brief, INPUTS / demo / "brief.txt")
        print(f"{demo}: {sorted(p.name for p in out_dir.iterdir())}")


if __name__ == "__main__":
    main()
