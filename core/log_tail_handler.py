from __future__ import annotations

import logging
import os
from collections import deque
from typing import TypeVar


_F = TypeVar("_F")

try:
    from typing import override as override
except Exception:
    try:
        from typing_extensions import override as override
    except Exception:
        def override(func: _F, /) -> _F:
            return func


class LastNFileHandler(logging.Handler):
    def __init__(self, file_path: str, max_records: int = 1000, encoding: str = "utf-8"):
        super().__init__()
        self.file_path: str = file_path
        self.encoding: str = encoding
        self.records: deque[str] = deque(maxlen=max_records)
        self._load_existing_records()

    def _load_existing_records(self):
        try:
            if os.path.exists(self.file_path):
                with open(self.file_path, encoding=self.encoding, errors="replace") as f:
                    for line in f.read().splitlines():
                        if line.strip():
                            self.records.append(line)
        except Exception:
            self.records.clear()

    @override
    def emit(self, record: logging.LogRecord) -> None:  # pyright: ignore[reportImplicitOverride]
        try:
            message = self.format(record)
            self.records.append(message)
            os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
            with open(self.file_path, "w", encoding=self.encoding, errors="replace") as f:
                _ = f.write("\n".join(self.records))
                if self.records:
                    _ = f.write("\n")
        except Exception:
            self.handleError(record)
