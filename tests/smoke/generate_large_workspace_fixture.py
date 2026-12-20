from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TypedDict


class FixtureBuildResult(TypedDict):
    fixture_root: Path
    large_file: Path
    large_file_size_bytes: int
    small_files: list[str]
    manifest: Path


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _create_large_file(path: Path, size_mb: int) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    size_bytes = max(1, int(size_mb)) * 1024 * 1024
    with path.open("wb") as handle:
        handle.truncate(size_bytes)
    return size_bytes


def _create_many_small_files(output_dir: Path, file_count: int) -> list[str]:
    created_files: list[str] = []
    normalized_count = max(0, int(file_count))
    if normalized_count == 0:
        return created_files

    for index in range(normalized_count):
        bucket = index % 5
        file_path = output_dir / "small_files" / f"bucket_{bucket}" / f"sample_{index:04d}.txt"
        _write_text(
            file_path,
            f"Small file #{index}\n"
            "This file exists to simulate repositories with many modest-sized files.\n",
        )
        created_files.append(str(file_path.relative_to(output_dir)).replace("\\", "/"))

    return created_files


def build_fixture(
    output_dir: Path,
    size_mb: int = 400,
    large_filename: str = "large_artifact.bin",
    many_small_files: int = 0,
) -> FixtureBuildResult:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    _write_text(
        output_dir / ".gitignore",
        "__pycache__/\n"
        "*.pyc\n"
        ".venv/\n"
        "node_modules/\n"
        "dist/\n"
        "logs/\n",
    )
    _write_text(
        output_dir / "README.md",
        "# Large Workspace Smoke Fixture\n\n"
        "This fixture contains frontend, backend, config, docs and tests plus one large artifact for UI/performance smoke testing.\n",
    )
    _write_text(
        output_dir / "package.json",
        json.dumps(
            {
                "name": "large-workspace-smoke-fixture",
                "private": True,
                "scripts": {
                    "dev": "vite",
                    "test": "pytest"
                }
            },
            indent=2,
        ),
    )
    _write_text(
        output_dir / "app" / "main.py",
        "from core.performance_mode import get_runtime_mode\n\n"
        "def describe_runtime_mode() -> str:\n"
        "    return f'Runtime mode: {get_runtime_mode()}'\n",
    )
    _write_text(
        output_dir / "frontend" / "src" / "components" / "AppShell.tsx",
        "export function AppShell() {\n"
        "  return <main className=\"app-shell\">Smoke Fixture Dashboard</main>;\n"
        "}\n",
    )
    _write_text(
        output_dir / "frontend" / "src" / "pages" / "Dashboard.tsx",
        "import { AppShell } from '../components/AppShell';\n\n"
        "export default function Dashboard() {\n"
        "  return <AppShell />;\n"
        "}\n",
    )
    _write_text(
        output_dir / "core" / "performance_mode.py",
        "from settings.profile import DEFAULT_MODE\n\n"
        "def get_runtime_mode() -> str:\n"
        "    return DEFAULT_MODE\n",
    )
    _write_text(
        output_dir / "backend" / "app.py",
        "from backend.services.mode_service import describe_mode\n\n"
        "def handle_status() -> dict[str, str]:\n"
        "    return {'status': 'ok', 'mode': describe_mode()}\n",
    )
    _write_text(
        output_dir / "backend" / "services" / "mode_service.py",
        "from settings.profile import DEFAULT_MODE\n\n"
        "def describe_mode() -> str:\n"
        "    return DEFAULT_MODE\n",
    )
    _write_text(
        output_dir / "settings" / "profile.py",
        "DEFAULT_MODE = 'balanced'\n"
        "SUPPORTED_MODES = ['fast', 'balanced', 'full-featured']\n",
    )
    _write_text(
        output_dir / "config" / "settings.yaml",
        "app:\n"
        "  name: large-workspace-smoke-fixture\n"
        "  feature_flags:\n"
        "    lazy_context: true\n",
    )
    _write_text(
        output_dir / "docs" / "architecture.md",
        "# Architecture\n\n"
        "- app/main.py asks core/performance_mode.py for the effective runtime mode.\n"
        "- frontend/src/pages/Dashboard.tsx renders the main shell.\n"
        "- backend/app.py exposes the same runtime mode from a service layer.\n"
        "- settings/profile.py keeps the default performance profile values.\n",
    )
    _write_text(
        output_dir / "scripts" / "build.ps1",
        "Write-Host 'Building large workspace smoke fixture'\n",
    )
    _write_text(
        output_dir / "assets" / "styles" / "theme.css",
        ".app-shell {\n  display: grid;\n  min-height: 100vh;\n  place-items: center;\n}\n",
    )
    _write_text(
        output_dir / "tests" / "test_runtime_mode.py",
        "from app.main import describe_runtime_mode\n\n"
        "def test_runtime_mode_description():\n"
        "    assert 'Runtime mode:' in describe_runtime_mode()\n",
    )
    _write_text(
        output_dir / "tests" / "integration" / "test_status_endpoint.py",
        "from backend.app import handle_status\n\n"
        "def test_status_endpoint_shape():\n"
        "    payload = handle_status()\n"
        "    assert payload['status'] == 'ok'\n"
        "    assert payload['mode'] == 'balanced'\n",
    )

    large_file_path = output_dir / "data" / large_filename
    large_file_size = _create_large_file(large_file_path, size_mb)
    small_file_paths = _create_many_small_files(output_dir, many_small_files)

    manifest = {
        "fixture_root": str(output_dir),
        "large_file": str(large_file_path),
        "large_file_size_mb": size_mb,
        "small_file_count": len(small_file_paths),
        "anchor_files": [
            ".gitignore",
            "README.md",
            "package.json",
            "app/main.py",
            "core/performance_mode.py",
            "frontend/src/components/AppShell.tsx",
            "frontend/src/pages/Dashboard.tsx",
            "backend/app.py",
            "backend/services/mode_service.py",
            "settings/profile.py",
            "config/settings.yaml",
            "docs/architecture.md",
        ],
        "small_files_root": "small_files" if small_file_paths else "",
    }
    _write_text(output_dir / "fixture_manifest.json", json.dumps(manifest, indent=2))

    return {
        "fixture_root": output_dir,
        "large_file": large_file_path,
        "large_file_size_bytes": large_file_size,
        "small_files": small_file_paths,
        "manifest": output_dir / "fixture_manifest.json",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a large workspace fixture for AI/performance smoke tests")
    parser.add_argument("output_dir", help="Directory where the fixture should be created")
    parser.add_argument("--size-mb", type=int, default=400, help="Large artifact size in MB")
    parser.add_argument("--large-filename", default="large_artifact.bin", help="Large artifact file name")
    parser.add_argument("--many-small-files", type=int, default=0, help="Optional number of small text files to generate")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = build_fixture(
        Path(args.output_dir),
        size_mb=args.size_mb,
        large_filename=args.large_filename,
        many_small_files=args.many_small_files,
    )
    print(f"Fixture created at: {result['fixture_root']}")
    print(f"Large file: {result['large_file']}")
    print(f"Small files: {len(result['small_files'])}")
    print(f"Manifest: {result['manifest']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())