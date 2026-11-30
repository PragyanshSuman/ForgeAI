"""Document ingestion: validate uploads, safely extract ZIPs, parse PDF/DOCX/TXT/MD/CSV."""
from __future__ import annotations

import hashlib
import io
import logging
import re
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd

from app.config import get_settings
from app.core.errors import PayloadTooLarge, ValidationFailed
from app.core.security import (
    ALLOWED_EXTENSIONS,
    ARCHIVE_EXTENSIONS,
    is_safe_archive_member,
    safe_filename,
    scan_for_injection,
)
from app.schemas.documents import DocumentSummary, ParsedDocument
from app.utils.text import is_heading

log = logging.getLogger("forgeai.ingestion")


def expand_upload(filename: str, data: bytes) -> list[tuple[str, bytes]]:
    """Validate an uploaded file and return (safe_name, bytes) pairs. ZIPs are expanded safely."""
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise PayloadTooLarge(f"{filename} exceeds {s.max_upload_mb} MB")
    name = safe_filename(filename)
    ext = Path(name).suffix.lower()
    if ext in ARCHIVE_EXTENSIONS:
        return _expand_zip(data)
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationFailed(f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS | ARCHIVE_EXTENSIONS)}")
    _sniff(name, data)
    return [(name, data)]


def _sniff(name: str, data: bytes) -> None:
    ext = Path(name).suffix.lower()
    if ext == ".pdf" and not data[:1024].lstrip().startswith(b"%PDF"):
        raise ValidationFailed(f"{name} is not a valid PDF")
    if ext == ".docx" and not data.startswith(b"PK"):
        raise ValidationFailed(f"{name} is not a valid DOCX")


def _expand_zip(data: bytes) -> list[tuple[str, bytes]]:
    s = get_settings()
    out: list[tuple[str, bytes]] = []
    total = 0
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValidationFailed("Invalid ZIP archive") from e
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if not is_safe_archive_member(info.filename):
                log.warning("Skipping unsafe ZIP member %s", info.filename)
                continue
            base = Path(info.filename.replace("\\", "/")).name
            if base.startswith(".") or "__MACOSX" in info.filename:
                continue
            ext = Path(base).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue
            total += info.file_size
            if total > s.max_zip_uncompressed_mb * 1024 * 1024:
                raise PayloadTooLarge("ZIP uncompressed size limit exceeded (possible zip bomb)")
            if info.compress_size and info.file_size / max(info.compress_size, 1) > 200:
                raise PayloadTooLarge(f"Suspicious compression ratio for {base}")
            content = zf.read(info)
            name = safe_filename(base)
            _sniff(name, content)
            out.append((name, content))
            if len(out) > s.max_files_per_run:
                raise ValidationFailed(f"Too many files in ZIP (max {s.max_files_per_run})")
    if not out:
        raise ValidationFailed("ZIP contained no supported documents (PDF, DOCX, TXT, MD, CSV)")
    return out


def _doc_id(name: str) -> str:
    return "D" + hashlib.sha1(name.encode()).hexdigest()[:8]


def parse_document(path: Path) -> ParsedDocument:
    ext = path.suffix.lower().lstrip(".")
    name = path.name
    if ext == "pdf":
        doc = _parse_pdf(path)
    elif ext == "docx":
        doc = ParsedDocument(doc_id=_doc_id(name), filename=name, doc_type="docx", text=_parse_docx(path))
    elif ext in ("txt", "md"):
        doc = ParsedDocument(doc_id=_doc_id(name), filename=name, doc_type=ext,
                             text=path.read_text(encoding="utf-8", errors="replace"))
    elif ext == "csv":
        doc = _parse_csv(path)
    else:
        raise ValidationFailed(f"Unsupported document type: {name}")
    doc.text = _clean(doc.text)
    if not doc.text.strip():
        raise ValidationFailed(f"{name}: no extractable text (scanned PDFs need OCR first)")
    doc.injection_flags = scan_for_injection(doc.text)
    return doc


def _clean(text: str) -> str:
    # NFKC folds PDF ligatures ("ﬁ" -> "fi"), full-width characters and odd spaces so text matching works
    text = unicodedata.normalize("NFKC", text).replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_pdf(path: Path) -> ParsedDocument:
    import fitz  # PyMuPDF

    with fitz.open(path) as pdf:
        pages = [p.get_text("text") for p in pdf]
    text = "\n\n".join(pages)
    return ParsedDocument(doc_id=_doc_id(path.name), filename=path.name, doc_type="pdf", text=text, pages=len(pages))


def _parse_docx(path: Path) -> str:
    import docx

    d = docx.Document(str(path))
    lines: list[str] = []
    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        lines.append(f"\n{t}\n" if style.startswith("heading") or style == "title" else t)
    for table in d.tables:
        rows = [[c.text.strip() for c in r.cells] for r in table.rows]
        if not rows:
            continue
        header = rows[0]
        for r in rows[1:]:
            lines.append("; ".join(f"{h}: {v}" for h, v in zip(header, r) if v))
    return "\n".join(lines)


def _parse_csv(path: Path) -> ParsedDocument:
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8", on_bad_lines="skip")
    except UnicodeDecodeError:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="latin-1", on_bad_lines="skip")
    df.columns = [str(c).strip() for c in df.columns]
    records = [
        f"[{path.name} row {i + 1}] " + "; ".join(f"{c}: {str(v).strip()}" for c, v in row.items() if str(v).strip())
        for i, row in df.iterrows()
    ]
    text = f"CSV table {path.name} with columns: {', '.join(df.columns)}\n" + "\n".join(records)
    return ParsedDocument(doc_id=_doc_id(path.name), filename=path.name, doc_type="csv", text=text,
                          rows=len(df), columns=list(df.columns), records=records)




def summarize(doc: ParsedDocument) -> DocumentSummary:
    headings = []
    for line in doc.text.splitlines():
        line = line.strip()
        if is_heading(line):
            headings.append(line.lstrip("# ").strip())
        if len(headings) >= 25:
            break
    preview = doc.text[:1200] if doc.doc_type != "csv" else "\n".join((doc.records or [])[:5])
    return DocumentSummary(
        doc_id=doc.doc_id, filename=doc.filename, doc_type=doc.doc_type, chars=doc.chars, pages=doc.pages,
        rows=doc.rows, columns=doc.columns, preview=preview, headings=headings, injection_flags=doc.injection_flags,
    )


def load_documents(folder: Path) -> list[ParsedDocument]:
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS)
    if not files:
        raise ValidationFailed("No supported documents found. Upload PDF, DOCX, TXT, MD or CSV files.")
    docs = []
    for f in files:
        docs.append(parse_document(f))
        log.info("Parsed %s (%d chars)", f.name, docs[-1].chars)
    return docs
