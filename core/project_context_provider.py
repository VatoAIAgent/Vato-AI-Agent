import os
import re
from typing import Dict, List


def build_project_context_snapshot(
    project_files: List[str],
    root_path: str = "",
) -> dict:
    if not project_files:
        return {"files": [], "file_names": set(), "extensions": set(),
                "frameworks": [], "function_names": set(), "class_names": set()}

    file_names: set[str] = set()
    extensions: set[str] = set()
    frameworks: list[str] = []
    function_names: set[str] = set()
    class_names: set[str] = set()

    for f in project_files:
        base = os.path.basename(f)
        base_lower = base.lower()
        file_names.add(base_lower)
        ext = os.path.splitext(base)[1].lower()
        if ext:
            extensions.add(ext)

        _scan_framework_indicators(base_lower, frameworks)
        _scan_file_function_class_names(f, root_path, function_names, class_names)

    return {
        "files": list(file_names),
        "file_names": file_names,
        "extensions": extensions,
        "frameworks": list(dict.fromkeys(frameworks)),
        "function_names": function_names,
        "class_names": class_names,
    }


_FRAMEWORK_INDICATORS = {
    "package.json": "node/npm",
    "tsconfig.json": "typescript",
    "vite.config.": "vite",
    "next.config.": "next.js",
    "tailwind.config.": "tailwind",
    "requirements.txt": "python/pip",
    "pyproject.toml": "python/modern",
    "setup.py": "python/setuptools",
    "pom.xml": "java/maven",
    "build.gradle": "java/gradle",
    "composer.json": "php/composer",
    "dockerfile": "docker",
    "docker-compose": "docker-compose",
    ".env": "env-config",
    "cargo.toml": "rust",
    "go.mod": "go",
    "gemfile": "ruby",
}


def _scan_framework_indicators(base_lower: str, frameworks: list[str]) -> None:
    for indicator, label in _FRAMEWORK_INDICATORS.items():
        if indicator in base_lower:
            if label not in frameworks:
                frameworks.append(label)
            return


def _scan_file_function_class_names(
    file_path: str,
    root_path: str,
    function_names: set[str],
    class_names: set[str],
) -> None:
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in ('.py', '.js', '.ts', '.jsx', '.tsx', '.php', '.java', '.go', '.rs'):
        return
    full = os.path.join(root_path, file_path) if root_path and not os.path.isabs(file_path) else file_path
    try:
        with open(full, encoding='utf-8', errors='replace') as fh:
            content = fh.read(4096)
    except Exception:
        return

    if ext == '.py':
        for m in re.finditer(r'^\s*def\s+(\w+)', content, re.MULTILINE):
            function_names.add(m.group(1).lower())
        for m in re.finditer(r'^\s*class\s+(\w+)', content, re.MULTILINE):
            class_names.add(m.group(1).lower())
    elif ext in ('.js', '.ts', '.jsx', '.tsx'):
        for m in re.finditer(r'(?:function|const|let|var)\s+(\w+)\s*[(=]', content):
            function_names.add(m.group(1).lower())
        for m in re.finditer(r'class\s+(\w+)', content):
            class_names.add(m.group(1).lower())


def compute_context_boost(
    text: str,
    context: dict,
) -> Dict[str, float]:
    boosts: Dict[str, float] = {}
    if not context or not context.get("file_names"):
        return boosts

    text_lower = text.lower()
    file_names = context["file_names"]
    function_names = context.get("function_names", set())
    class_names = context.get("class_names", set())
    frameworks = context.get("frameworks", [])

    target_words = re.findall(r'\b([a-zğüşıöç][a-zğüşıöç0-9_]{2,})\b', text_lower)

    matched_files = 0
    for word in target_words:
        for fn in file_names:
            fn_no_ext = os.path.splitext(fn)[0]
            if word in fn_no_ext or fn_no_ext in word:
                matched_files += 1
                break
        if word in function_names or word in class_names:
            matched_files += 1

    if matched_files >= 1:
        has_edit_signal = bool(re.search(
            r"\b(update|change|modify|edit|düzenle|değiştir|güncelle|ekle|add|remove|delete)\b", text_lower
        ))
        if has_edit_signal or matched_files >= 2:
            boosts["edit"] = max(boosts.get("edit", 0), min(matched_files * 0.5, 1.6))

    has_create_signal = bool(re.search(
        r"\b(oluştur|yarat|create|make|build|generate|scaffold|yeni|new)\b", text_lower
    ))
    if has_create_signal and matched_files == 0:
        boosts["create"] = 0.6

    has_fix_signal = bool(re.search(
        r"\b(fix|düzelt|debug|çöz|hata|bug|broken|çalışmıyor)\b", text_lower
    ))
    if has_fix_signal and matched_files >= 1:
        boosts["debug_fix"] = matched_files * 0.3

    for framework in frameworks:
        fw_lower = framework.lower()
        if fw_lower in text_lower or any(part in text_lower for part in fw_lower.split('/')):
            boosts["edit"] = boosts.get("edit", 0) + 0.3
            break

    return boosts
