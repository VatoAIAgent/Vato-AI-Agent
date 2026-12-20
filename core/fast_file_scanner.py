"""
Fast File Scanner - Memory-Mapped File Access
mmap tabanlı büyük dosya tarama: O(1) random access, O(log n) line lookup
Chunk-based scanning yerine kernel-level memory mapping kullanır.
"""

import mmap
import bisect
import os
import logging
from typing import List, Tuple


class FastFileScanner:
    """
    Memory-mapped file scanner.
    - mmap OS virtual memory kullanır → büyük dosyalar için minimal RAM
    - mmap.find() kernel-level search → Python str.find()'den 10-50x hızlı
    - Satır indexi bir kez hesaplanır, sonra O(1) random access
    """

    def __init__(self, file_path: str):
        self._file_path = file_path
        self._file = None
        self._mm = None
        self._line_offsets: List[int] = []
        self._open(file_path)

    def _open(self, file_path: str) -> None:
        file_size = os.path.getsize(file_path)
        if file_size == 0:
            self._line_offsets = [0]
            return

        self._file = open(file_path, 'rb')
        try:
            self._mm = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        except (ValueError, OSError) as e:
            # mmap fails on empty files or permission issues
            self._file.close()
            self._file = None
            raise OSError(f"Cannot mmap file {file_path}: {e}") from e

        self._line_offsets = self._build_line_index()

    def _build_line_index(self) -> List[int]:
        """Satır offset'lerini bir kez hesapla — O(n) sadece ilk açılışta"""
        offsets = [0]
        pos = 0
        mm = self._mm
        if mm is None:
            return offsets
        size = mm.size()
        while pos < size:
            pos = mm.find(b'\n', pos)
            if pos == -1:
                break
            pos += 1
            if pos < size:
                offsets.append(pos)
        return offsets

    @property
    def total_lines(self) -> int:
        return len(self._line_offsets)

    @property
    def file_size(self) -> int:
        if self._mm:
            return self._mm.size()
        return 0

    def get_lines(self, start: int, end: int) -> str:
        """
        O(1) — herhangi bir satır aralığını anında oku.
        start ve end 0-indexed, end exclusive.
        """
        if not self._mm:
            return ""

        start = max(0, start)
        end = min(end, len(self._line_offsets))
        if start >= end:
            return ""

        byte_start = self._line_offsets[start]
        if end < len(self._line_offsets):
            byte_end = self._line_offsets[end]
        else:
            byte_end = self._mm.size()

        return self._mm[byte_start:byte_end].decode('utf-8', errors='replace')

    def get_line(self, line_num: int) -> str:
        """Tek satır oku (0-indexed)"""
        return self.get_lines(line_num, line_num + 1).rstrip('\n\r')

    def search(self, pattern: str, max_results: int = 1000) -> List[Tuple[int, str]]:
        """
        Memory-mapped search — OS kernel optimizasyonu kullanır.
        Returns: [(line_number, line_content), ...]
        """
        if not self._mm:
            return []

        pattern_bytes = pattern.encode('utf-8')
        results = []
        pos = 0

        while len(results) < max_results:
            pos = self._mm.find(pattern_bytes, pos)
            if pos == -1:
                break
            line_num = bisect.bisect_right(self._line_offsets, pos) - 1
            line_content = self.get_line(line_num)
            # Aynı satırı tekrar ekleme
            if not results or results[-1][0] != line_num:
                results.append((line_num, line_content))
            pos += 1

        return results

    def search_regex(self, pattern: str, max_results: int = 1000) -> List[Tuple[int, str]]:
        """Regex-based search on mmap content"""
        import re
        if not self._mm:
            return []

        results = []
        try:
            compiled = re.compile(pattern.encode('utf-8'), re.IGNORECASE)
            for match in compiled.finditer(self._mm):
                if len(results) >= max_results:
                    break
                pos = match.start()
                line_num = bisect.bisect_right(self._line_offsets, pos) - 1
                line_content = self.get_line(line_num)
                if not results or results[-1][0] != line_num:
                    results.append((line_num, line_content))
        except re.error as e:
            logging.warning(f"[FastFileScanner] Regex error: {e}")

        return results

    def get_context(self, line_num: int, context_lines: int = 3) -> str:
        """Bir satırın etrafındaki context'i döndür"""
        start = max(0, line_num - context_lines)
        end = min(self.total_lines, line_num + context_lines + 1)
        return self.get_lines(start, end)

    def read_all(self) -> str:
        """Tüm dosyayı oku (küçük dosyalar için convenience method)"""
        if not self._mm:
            return ""
        return self._mm[:].decode('utf-8', errors='replace')

    def close(self) -> None:
        if self._mm:
            self._mm.close()
            self._mm = None
        if self._file:
            self._file.close()
            self._file = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def __del__(self):
        self.close()


# Cache for open scanners (LRU-style)
_scanner_cache: dict = {}

def _get_cache_max() -> int:
    try:
        from core.adaptive_config import adaptive_get_int
        return adaptive_get_int('scanner_cache_max')
    except Exception:
        return 20


def get_scanner(file_path: str) -> FastFileScanner:
    """
    Cached scanner factory. Dosya değişmişse yeniden açar.
    """
    abs_path = os.path.abspath(file_path)
    try:
        stat = os.stat(abs_path)
        signature = (getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000)), stat.st_size)
    except OSError:
        signature = None

    if abs_path in _scanner_cache:
        cached_scanner, cached_signature = _scanner_cache[abs_path]
        if signature is not None and cached_signature == signature:
            return cached_scanner
        else:
            # Dosya değişmiş, eski scanner'ı kapat
            cached_scanner.close()

    # Yeni scanner oluştur
    scanner = FastFileScanner(abs_path)
    _scanner_cache[abs_path] = (scanner, signature)

    # Cache boyutu kontrolü
    if len(_scanner_cache) > _get_cache_max():
        oldest_key = next(iter(_scanner_cache))
        old_scanner, _ = _scanner_cache.pop(oldest_key)
        old_scanner.close()

    return scanner


def invalidate_scanner(file_path: str) -> bool:
    abs_path = os.path.abspath(file_path)
    if abs_path not in _scanner_cache:
        return False
    scanner, _sig = _scanner_cache.pop(abs_path)
    try:
        scanner.close()
    except Exception:
        pass
    return True
