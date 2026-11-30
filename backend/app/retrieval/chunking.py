"""Chunking: recursive character splitting for prose, row-grouping for CSV tables."""
from __future__ import annotations

from app.schemas.agent import ChunkingConfig
from app.schemas.documents import Chunk, ParsedDocument
from app.utils.text import is_heading

_SEPARATORS = ["\n\n", "\n", ". ", "; ", " "]


def _split(text: str, size: int, seps: list[str]) -> list[str]:
    if len(text) <= size:
        return [text]
    if not seps:
        return [text[i : i + size] for i in range(0, len(text), size)]
    sep, rest = seps[0], seps[1:]
    pieces = text.split(sep)
    out: list[str] = []
    buf = ""
    for p in pieces:
        cand = (buf + sep + p) if buf else p
        if len(cand) <= size:
            buf = cand
        else:
            if buf:
                out.append(buf)
            if len(p) > size:
                out.extend(_split(p, size, rest))
                buf = ""
            else:
                buf = p
    if buf:
        out.append(buf)
    return out


def _with_overlap(pieces: list[str], overlap: int) -> list[str]:
    if overlap <= 0 or len(pieces) < 2:
        return pieces
    out = [pieces[0]]
    for prev, cur in zip(pieces, pieces[1:]):
        tail = prev[-overlap:]
        sp = tail.find(" ")
        tail = tail[sp + 1 :] if 0 <= sp < len(tail) - 1 else tail
        out.append(tail + " " + cur)
    return out


def _section_for(text: str, offset: int) -> str | None:
    head = text[:offset]
    for line in reversed(head.splitlines()[-60:]):
        s = line.strip()
        if is_heading(s):
            return s.lstrip("# ").strip()
    return None


def chunk_document(doc: ParsedDocument, cfg: ChunkingConfig) -> list[Chunk]:
    chunks: list[Chunk] = []
    if doc.doc_type == "csv" and doc.records:
        n = max(1, cfg.csv_rows_per_chunk)
        header = f"Table {doc.filename} (columns: {', '.join(doc.columns or [])})\n"
        for i in range(0, len(doc.records), n):
            body = "\n".join(doc.records[i : i + n])
            chunks.append(Chunk(chunk_id="", doc_id=doc.doc_id, source=doc.filename, text=header + body,
                                position=len(chunks), section=f"rows {i + 1}-{min(i + n, len(doc.records))}"))
        return chunks
    raw = _split(doc.text, cfg.chunk_size, _SEPARATORS)
    pieces = _with_overlap(raw, cfg.chunk_overlap)
    cursor = 0
    for r, p in zip(raw, pieces):
        p = p.strip()
        if len(p) < 20:
            continue
        # locate the raw (non-overlapped) piece to find which section it belongs to
        rs = r.strip()
        idx = doc.text.find(rs[:80], cursor)
        if idx >= 0:
            cursor = idx
        first_line = rs.split("\n", 1)[0]
        section = _section_for(doc.text, cursor + len(first_line) + 1)
        text = f"[Section: {section}]\n{p}" if section and section not in p[:120] else p
        chunks.append(Chunk(chunk_id="", doc_id=doc.doc_id, source=doc.filename, text=text,
                            position=len(chunks), section=section))
    return chunks


def chunk_corpus(docs: list[ParsedDocument], cfg: ChunkingConfig) -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for d in docs:
        all_chunks.extend(chunk_document(d, cfg))
    for i, c in enumerate(all_chunks, start=1):
        c.chunk_id = f"C{i}"
    return all_chunks
