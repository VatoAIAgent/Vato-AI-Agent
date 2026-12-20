"""Thread-safe collection wrappers for shared mutable state."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import nullcontext


def get_lock_or_nullcontext(obj: object, lock_name: str):
    """Return the lock if it exists on obj, otherwise a no-op nullcontext."""
    lock = getattr(obj, lock_name, None)
    if lock is not None:
        return lock
    return nullcontext()


class ThreadSafeStringSet:
    """A set of strings protected by a threading.Lock."""

    __slots__ = ("_lock", "_set")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._set: set[str] = set()

    def add(self, item: str) -> None:
        with self._lock:
            self._set.add(item)

    def discard(self, item: str) -> None:
        with self._lock:
            self._set.discard(item)

    def clear(self) -> None:
        with self._lock:
            self._set.clear()

    def copy(self) -> set[str]:
        with self._lock:
            return set(self._set)

    def update(self, items: set[str]) -> None:
        with self._lock:
            self._set.update(items)

    def __len__(self) -> int:
        with self._lock:
            return len(self._set)

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            _snapshot = list(self._set)
        return iter(_snapshot)

    def __contains__(self, item: str) -> bool:
        with self._lock:
            return item in self._set

    def __bool__(self) -> bool:
        with self._lock:
            return bool(self._set)


class ThreadSafeDict:
    """A dict[str, str] protected by a threading.Lock."""

    __slots__ = ("_lock", "_dict")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._dict: dict[str, str] = {}

    def __setitem__(self, key: str, value: str) -> None:
        with self._lock:
            self._dict[key] = value

    def __getitem__(self, key: str) -> str:
        with self._lock:
            return self._dict[key]

    def __delitem__(self, key: str) -> None:
        with self._lock:
            del self._dict[key]

    def get(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            return self._dict.get(key, default)

    def pop(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            return self._dict.pop(key, default)

    def setdefault(self, key: str, default: str = "") -> str:
        with self._lock:
            return self._dict.setdefault(key, default)

    def __contains__(self, key: str) -> bool:
        with self._lock:
            return key in self._dict

    def __len__(self) -> int:
        with self._lock:
            return len(self._dict)

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            _snapshot = list(self._dict.keys())
        return iter(_snapshot)

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._dict.keys())

    def values(self) -> list[str]:
        with self._lock:
            return list(self._dict.values())

    def items(self) -> list[tuple[str, str]]:
        with self._lock:
            return list(self._dict.items())

    def update(self, other: dict[str, str]) -> None:
        with self._lock:
            self._dict.update(other)

    def copy(self) -> dict[str, str]:
        with self._lock:
            return dict(self._dict)

    def clear(self) -> None:
        with self._lock:
            self._dict.clear()
