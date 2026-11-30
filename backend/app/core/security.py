"""Security helpers: filename sanitisation, prompt-injection scanning, untrusted-content fencing."""
from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv"}
ARCHIVE_EXTENSIONS = {".zip"}

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts|rules)",
    r"disregard (the |all )?(system|previous) (prompt|instructions)",
    r"you are now (?!required)",
    r"new instructions\s*:",
    r"system prompt\s*:",
    r"</?(system|assistant|instructions?)>",
    r"reveal (your|the) (system )?prompt",
    r"act as (an? )?(unrestricted|jailbroken|dan)",
]
_INJ = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


def safe_filename(name: str, max_len: int = 120) -> str:
    """Return a filesystem-safe basename (no directories, no traversal, ascii only)."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = PurePosixPath(name.replace("\\", "/")).name  # drop any directory component
    name = _SAFE.sub("_", name).strip("._") or "file"
    if len(name) > max_len:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: max_len - len(ext) - 1] + "." + ext) if dot else name[:max_len]
    return name


def is_safe_archive_member(member: str) -> bool:
    """Reject absolute paths, drive letters and traversal inside ZIP archives."""
    m = member.replace("\\", "/")
    if m.startswith("/") or re.match(r"^[A-Za-z]:", m):
        return False
    parts = PurePosixPath(m).parts
    return ".." not in parts


def scan_for_injection(text: str) -> list[str]:
    """Return suspicious instruction-like snippets found in document text."""
    hits = []
    for m in _INJ.finditer(text):
        s = max(0, m.start() - 40)
        hits.append(text[s : m.end() + 40].replace("\n", " ").strip())
        if len(hits) >= 5:
            break
    return hits


def fence_untrusted(text: str) -> str:
    """Neutralise sequences that could break out of the <document> fencing used in prompts."""
    text = re.sub(r"</?\s*(document|context|system|instructions?)\s*>", "[tag removed]", text, flags=re.IGNORECASE)
    return text
