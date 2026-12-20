import re
import ast
import io
import tokenize
from typing import List, Dict, Any, Tuple

try:
    from wordfreq import zipf_frequency  # pyright: ignore[reportMissingImports]
except Exception:
    zipf_frequency = None


def is_spellcheck_available() -> bool:
    return zipf_frequency is not None


_WORD_RE = re.compile(r"[A-Za-zÇĞİÖŞÜçğıöşü]{4,}")
_SKIP_WORDS = {
    "todo",
    "fixme",
    "vato",
    "editor",
    "python",
    "javascript",
    "typescript",
    "html",
    "css",
    "json",
    "http",
    "https",
    "localhost",
}


def _max_zipf(word: str) -> float:
    if not zipf_frequency:
        return 10.0
    w = (word or "").casefold()
    try:
        return max(
            float(zipf_frequency(w, "tr") or 0.0),
            float(zipf_frequency(w, "en") or 0.0),
        )
    except Exception:
        return 0.0


def _iter_python_text_chunks(code: str) -> List[Tuple[int, str]]:
    chunks: List[Tuple[int, str]] = []
    if code is None:
        return chunks
    try:
        reader = io.StringIO(code).readline
        for tok in tokenize.generate_tokens(reader):
            if tok.type == tokenize.COMMENT:
                line = int(tok.start[0])
                text = tok.string.lstrip("#").strip()
                if text:
                    chunks.append((line, text))
            elif tok.type == tokenize.STRING:
                line = int(tok.start[0])
                raw = tok.string
                try:
                    val = ast.literal_eval(raw)
                except Exception:
                    val = None
                if isinstance(val, str):
                    text = val.strip()
                    if text:
                        chunks.append((line, text))
    except Exception:
        return chunks
    return chunks


def get_spelling_diagnostics(file_path: str, code: str, max_items: int = 60, threshold: float = 3.0, mode: str = "comments_strings") -> List[Dict[str, Any]]:
    if not is_spellcheck_available():
        return []

    if not file_path:
        return []

    low = file_path.lower()
    chunks: List[Tuple[int, str]] = []
    if mode == "all_text":
        chunks = [(i + 1, ln) for i, ln in enumerate((code or "").splitlines())]
    else:
        if low.endswith(".py"):
            chunks = _iter_python_text_chunks(code or "")
        elif low.endswith((".txt", ".md")):
            chunks = [(i + 1, ln) for i, ln in enumerate((code or "").splitlines())]
        else:
            return []

    if not chunks:
        return []

    out: List[Dict[str, Any]] = []
    seen = set()
    for line_no, text in chunks:
        for m in _WORD_RE.finditer(text):
            w = m.group(0)
            wl = w.casefold()
            if wl in _SKIP_WORDS:
                continue
            if wl in seen:
                continue
            if len(wl) < 4:
                continue
            if wl.isupper():
                continue
            if "_" in w or any(ch.isdigit() for ch in w):
                continue
            seen.add(wl)

            score = _max_zipf(wl)
            try:
                thr = float(threshold)
            except Exception:
                thr = 3.0
            if score >= thr:
                continue

            out.append({
                "severity": "WARNING",
                "message": f"Possible typo: '{w}'",
                "file": file_path,
                "line": int(line_no) if line_no else 0,
                "source": "spelling",
            })
            if len(out) >= int(max_items):
                return out

    return out
