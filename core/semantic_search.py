"""
Semantic Search — lightweight TF-IDF + cosine similarity for code fragments.

No external dependencies (pure stdlib). Designed for repository-scale
keyword-overlap search when exact symbol names are unknown.

Usage:
    from core.semantic_search import SemanticIndex
    idx = SemanticIndex()
    idx.add_document("auth.py", "def login(): pass")
    idx.add_document("user.py", "class UserManager: ...")
    results = idx.search("authenticate user credentials")
    # -> [("auth.py", 0.78), ("user.py", 0.12)]
"""

from __future__ import annotations

import math
import re
from typing import Dict


def _tokenize(text: str) -> list[str]:
    """Lower-case alphanumeric tokens, splitting snake_case / camelCase / digit transitions."""
    raw = re.findall(r"[a-z0-9_]+", text.lower())
    tokens: list[str] = []
    for word in raw:
        # Split snake_case
        parts = word.split("_")
        for p in parts:
            if not p:
                continue
            # Split camelCase / PascalCase and digit transitions (func0 -> func 0)
            split = re.sub(r"([a-z])([0-9])|([0-9])([a-z])|([a-z0-9])([A-Z])", r"\1\3\5 \2\4\6", p)
            tokens.extend(split.lower().split())
    return tokens


class SemanticIndex:
    """In-memory TF-IDF index for a small-to-medium corpus (< 10K docs)."""

    def __init__(self) -> None:
        self._docs: Dict[str, str] = {}
        self._tf: Dict[str, Dict[str, float]] = {}
        self._idf: Dict[str, float] = {}
        self._norms: Dict[str, float] = {}
        self._dirty = True

    # ── Public API ──────────────────────────────────────────────────

    def add_document(self, doc_id: str, content: str) -> None:
        """Add or overwrite a document."""
        self._docs[doc_id] = content
        self._dirty = True

    def remove_document(self, doc_id: str) -> None:
        """Remove a document from the index."""
        self._docs.pop(doc_id, None)
        self._dirty = True

    def search(self, query: str, limit: int = 5) -> list[tuple[str, float]]:
        """Return top-*limit* (doc_id, score) tuples sorted by cosine similarity."""
        if not self._docs:
            return []
        self._ensure_index()

        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        q_tf: Dict[str, float] = {}
        for t in q_tokens:
            q_tf[t] = q_tf.get(t, 0.0) + 1.0
        for t in q_tf:
            q_tf[t] = 1 + math.log(q_tf[t])

        q_vec = {t: q_tf[t] * self._idf.get(t, 0.0) for t in q_tf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0:
            return []

        scores: list[tuple[str, float]] = []
        for doc_id, d_vec in self._tf.items():
            dot = sum(q_vec.get(t, 0.0) * d_vec.get(t, 0.0) for t in q_vec)
            doc_norm = self._norms.get(doc_id, 0.0)
            if doc_norm == 0:
                continue
            score = dot / (q_norm * doc_norm)
            if score > 0:
                scores.append((doc_id, round(score, 4)))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:limit]

    def get_stats(self) -> dict[str, int]:
        """Quick diagnostic stats."""
        self._ensure_index()
        return {
            "documents": len(self._docs),
            "unique_terms": len(self._idf),
        }

    # ── Internal helpers ────────────────────────────────────────────

    def _ensure_index(self) -> None:
        if not self._dirty:
            return
        self._rebuild()
        self._dirty = False

    def _rebuild(self) -> None:
        # Term frequencies per document
        raw_tf: Dict[str, Dict[str, float]] = {}
        doc_freq: Dict[str, int] = {}

        for doc_id, content in self._docs.items():
            tokens = _tokenize(content)
            freq: Dict[str, float] = {}
            for t in tokens:
                freq[t] = freq.get(t, 0.0) + 1.0
            # Log normalization
            for t in freq:
                freq[t] = 1 + math.log(freq[t])
                doc_freq[t] = doc_freq.get(t, 0) + 1
            raw_tf[doc_id] = freq

        # IDF
        n_docs = len(self._docs)
        self._idf = {
            t: math.log((n_docs + 1) / (df + 1)) + 1
            for t, df in doc_freq.items()
        }

        # TF-IDF vectors + norms
        self._tf = {}
        self._norms = {}
        for doc_id, freq in raw_tf.items():
            vec = {t: freq[t] * self._idf[t] for t in freq}
            self._tf[doc_id] = vec
            self._norms[doc_id] = math.sqrt(sum(v * v for v in vec.values()))
