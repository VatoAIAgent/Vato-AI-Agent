"""Large Workspace Performance Benchmark

Measures indexing and search latency for the repository_index and
semantic_search subsystems on large workspaces.

Usage:
    # 1. Generate a large fixture (optional, if not already present)
    python tests/smoke/generate_large_workspace_fixture.py --output /tmp/large_ws --many-small-files 5000

    # 2. Run benchmark
    python tests/benchmark/large_workspace_perf_runner.py --workspace /tmp/large_ws

    # 3. With custom file counts
    python tests/benchmark/large_workspace_perf_runner.py --workspace /tmp/large_ws --files 10000
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from core.repository_index import RepositoryIndex
from core.semantic_search import SemanticIndex


@dataclass
class BenchmarkResult:
    name: str
    elapsed_ms: float
    item_count: int = 0
    notes: str = ""


def count_files(workspace: Path) -> tuple[int, int]:
    """Return (total_files, python_files)."""
    total = 0
    py_files = 0
    for root, _, files in os.walk(workspace):
        for f in files:
            total += 1
            if f.endswith(".py"):
                py_files += 1
    return total, py_files


def benchmark_indexing(workspace: Path) -> BenchmarkResult:
    """Time how long repository_index takes to index the workspace."""
    index = RepositoryIndex(str(workspace))
    start = time.perf_counter()
    index.index_workspace()
    elapsed_ms = (time.perf_counter() - start) * 1000
    symbol_count = len(index._symbols)
    return BenchmarkResult(
        name="repository_index.index_workspace",
        elapsed_ms=round(elapsed_ms, 2),
        item_count=symbol_count,
        notes=f"Indexed {symbol_count} symbols",
    )


def benchmark_search_symbol(workspace: Path, index: RepositoryIndex, queries: list[str]) -> list[BenchmarkResult]:
    """Time symbol search queries."""
    results: list[BenchmarkResult] = []
    for q in queries:
        start = time.perf_counter()
        hits = index.search_symbol(q, limit=5)
        elapsed_ms = (time.perf_counter() - start) * 1000
        results.append(
            BenchmarkResult(
                name=f"search_symbol('{q}')",
                elapsed_ms=round(elapsed_ms, 2),
                item_count=len(hits),
                notes=f"{len(hits)} hits",
            )
        )
    return results


def benchmark_semantic_search(workspace: Path, documents: list[str], query: str) -> tuple[BenchmarkResult, BenchmarkResult]:
    """Time TF-IDF semantic search over a set of documents."""
    idx = SemanticIndex()
    start = time.perf_counter()
    for i, doc in enumerate(documents):
        idx.add_document(f"doc_{i}", doc)
    elapsed_ms = (time.perf_counter() - start) * 1000
    indexing_result = BenchmarkResult(
        name="semantic_index.add_documents",
        elapsed_ms=round(elapsed_ms, 2),
        item_count=len(documents),
        notes=f"Indexed {len(documents)} docs",
    )

    start = time.perf_counter()
    hits = idx.search(query, limit=5)
    elapsed_ms = (time.perf_counter() - start) * 1000
    search_result = BenchmarkResult(
        name=f"semantic_index.search('{query}')",
        elapsed_ms=round(elapsed_ms, 2),
        item_count=len(hits),
        notes=f"{len(hits)} hits",
    )
    return indexing_result, search_result


def print_report(results: list[BenchmarkResult]) -> None:
    print("\n" + "=" * 70)
    print("Large Workspace Performance Report")
    print("=" * 70)
    for r in results:
        print(f"{r.name:45s} {r.elapsed_ms:>10.2f} ms  ({r.notes})")
    latencies = [r.elapsed_ms for r in results if r.elapsed_ms > 0]
    if latencies:
        print(f"\nTotal elapsed: {sum(latencies):.2f} ms")
        print(f"Avg latency:   {statistics.mean(latencies):.2f} ms")
        print(f"Max latency:   {max(latencies):.2f} ms")
    print("=" * 70)


def main() -> int:
    parser = argparse.ArgumentParser(description="Large Workspace Performance Benchmark")
    parser.add_argument("--workspace", type=str, default="", help="Path to workspace root")
    parser.add_argument("--files", type=int, default=0, help="Number of small files to generate if workspace missing")
    args = parser.parse_args()

    workspace: Path
    if args.workspace:
        workspace = Path(args.workspace).resolve()
        if not workspace.exists():
            print(f"Workspace not found: {workspace}")
            return 1
    else:
        workspace = Path(tempfile.mkdtemp(prefix="vato_large_ws_"))
        print(f"Generating temporary workspace: {workspace}")
        from tests.smoke.generate_large_workspace_fixture import build_fixture

        build_fixture(workspace, many_small_files=max(100, args.files or 500))

    total_files, py_files = count_files(workspace)
    print(f"Workspace: {workspace}")
    print(f"Total files: {total_files} | Python files: {py_files}")

    results: list[BenchmarkResult] = []

    # 1. Repository index
    idx_result = benchmark_indexing(workspace)
    results.append(idx_result)

    # Re-use the index for search_symbol benchmarks
    index = RepositoryIndex(str(workspace))
    index.index_workspace()
    search_results = benchmark_search_symbol(
        workspace,
        index,
        queries=["get_runtime_mode", "describe_mode", "handle_status", "AppShell", "Dashboard"],
    )
    results.extend(search_results)

    # 2. Semantic search (simulate document set)
    docs = [
        "Authentication module handles user login and token refresh.",
        "Database layer provides connection pooling and query caching.",
        "Frontend dashboard renders charts and real-time metrics.",
        "API gateway routes requests to microservices.",
        "Logging service collects structured logs from all components.",
    ] * 100  # 500 docs
    idx_res, search_res = benchmark_semantic_search(workspace, docs, "user login token refresh")
    results.append(idx_res)
    results.append(search_res)

    print_report(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
