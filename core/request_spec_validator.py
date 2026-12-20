import os
import posixpath
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from collections.abc import Callable


@dataclass
class SpecValidationIssue:
    severity: str
    message: str
    file_path: str = ""
    suggestion: str = ""
    blocking: bool = True
    blocking_stage: str = "task"

    def to_display_string(self) -> str:
        prefix = f"{self.file_path}: " if self.file_path else ""
        if self.suggestion:
            return f"{prefix}{self.message} ({self.suggestion})"
        return f"{prefix}{self.message}"


@dataclass
class RequestSpec:
    original_request: str = ""
    required_files: List[str] = field(default_factory=list)
    required_html_files: List[str] = field(default_factory=list)
    shared_css_files: List[str] = field(default_factory=list)
    shared_js_files: List[str] = field(default_factory=list)
    single_file_html_requested: bool = False
    inline_assets_required: bool = False
    allow_google_fonts: bool = False
    forbid_external_resources: bool = False
    require_unique_titles: bool = False
    require_meta_description: bool = False
    require_semantic_html: bool = False
    require_responsive_viewport: bool = False
    require_consistent_navigation: bool = False
    require_single_active_nav: bool = False
    require_shared_assets: bool = False
    require_multi_page: bool = False
    require_single_h1: bool = False
    require_shared_layout_usage: bool = False
    require_centralized_data_access: bool = False

    @property
    def is_active(self) -> bool:
        return bool(self.required_files or self.required_html_files or self.single_file_html_requested)


@dataclass
class WorkspaceValidationReport:
    issues: List[SpecValidationIssue] = field(default_factory=list)

    def blocking_issues(self) -> List[SpecValidationIssue]:
        return [issue for issue in self.issues if issue.blocking or issue.severity == "error"]

    def blocking_messages(self) -> List[str]:
        return [issue.to_display_string() for issue in self.blocking_issues()]

    def blocking_signature(self) -> str:
        messages = sorted(self.blocking_messages())
        return "||".join(messages)


class RequestSpecCompiler:
    _FILE_RE = re.compile(r"(?<![A-Za-z0-9_/\\.-])([A-Za-z0-9_.\\/-]+\.(?:html|htm|css|js|mjs|cjs|py|json|md|txt|php|asp|aspx|jsp|jsx|tsx|vue|svelte))\b", re.IGNORECASE)
    _WEB_PAGE_EXTENSIONS = (".html", ".htm", ".php", ".asp", ".aspx", ".jsp", ".jsx", ".tsx", ".vue", ".svelte")
    _SUPPORT_FILE_BASENAMES = {
        "header", "footer", "head", "nav", "navbar", "sidebar", "menu",
        "layout", "layouts", "template", "templates", "partial", "partials",
        "include", "includes", "function", "functions", "helper", "helpers",
        "util", "utils", "common", "shared", "config", "settings", "bootstrap",
        "init", "db", "database", "connection", "session", "middleware", "auth",
        "service", "services", "model", "models", "controller", "controllers",
    }
    _ACTION_SCRIPT_BASENAMES = {
        "logout", "callback", "webhook", "process", "handler", "submit", "action",
        "install", "upgrade", "migrate", "seed",
    }
    _SUPPORT_DIR_NAMES = {
        "components", "component", "partials", "partial", "includes", "include",
        "layouts", "layout", "helpers", "helper", "utils", "util", "lib", "libs",
        "services", "service", "common", "shared", "store", "stores", "hooks",
    }

    def compile(self, request_text: str) -> RequestSpec:
        text = str(request_text or "")
        lowered = text.lower()
        required_files = self._extract_required_files(text)

        single_file_html_requested = self._contains_any(
            lowered,
            [
                "tek html dosyasi",
                "tek html dosyasında",
                "tek html dosyasinda",
                "tum kodu tek html dosyasinda ver",
                "tüm kodu tek html dosyasında ver",
                "single page",
                "single-page",
                "tek sayfalik",
                "tek sayfalık",
            ],
        )
        page_files = [
            path for path in required_files
            if self._is_likely_page_file(path)
        ]
        css_files = [path for path in required_files if path.lower().endswith(".css")]
        js_files = [path for path in required_files if path.lower().endswith(".js")]

        # In single-file mode, do not force index.html when the prompt does not
        # explicitly name an HTML file. This keeps completion from being blocked
        # by a synthetic filename requirement.
        if single_file_html_requested and not page_files:
            page_files = []

        allow_google_fonts = self._contains_any(
            lowered,
            [
                "google fonts kullan",
                "google font kullan",
                "google fonts",
            ],
        )
        require_shared_assets = self._contains_any(
            lowered,
            [
                "ayni css ve js dosyalari kullanilmali",
                "aynı css ve js dosyaları kullanılmalı",
                "tum sayfalarda ayni css ve js",
                "tüm sayfalarda aynı css ve js",
                "shared css",
                "shared js",
            ],
        ) and not single_file_html_requested
        require_shared_layout_usage = self._contains_any(
            lowered,
            [
                "include/require dogru kullan",
                "include/require doğru kullan",
                "shared header/footer",
                "ortak header/footer",
                "header.php ve footer.php kullan",
                "header.php footer.php kullan",
                "shared layout",
            ],
        )
        require_centralized_data_access = self._contains_any(
            lowered,
            [
                "kodlari functions.php'ye al",
                "kodları functions.php'ye al",
                "tekrar eden kodlari functions.php'ye al",
                "tekrar eden kodları functions.php'ye al",
                "functions.php kullan",
                "functions.php uzerinden",
                "functions.php üzerinden",
            ],
        )

        return RequestSpec(
            original_request=text,
            required_files=required_files,
            required_html_files=page_files,
            shared_css_files=css_files,
            shared_js_files=js_files,
            single_file_html_requested=single_file_html_requested,
            inline_assets_required=False,  # External CSS/JS links allowed
            allow_google_fonts=allow_google_fonts,
            forbid_external_resources=False,  # External resource restriction is always OFF
            require_unique_titles=self._contains_any(
                lowered,
                [
                    "unique <title>",
                    "unique title",
                    "benzersiz <title>",
                    "benzersiz title",
                ],
            ),
            require_meta_description=self._contains_any(
                lowered,
                [
                    "meta description",
                    "meta aciklama",
                    "meta açıklama",
                ],
            ),
            require_semantic_html=self._contains_any(
                lowered,
                [
                    "semantic html",
                    "semantik html",
                    "semantic markup",
                    "semantik markup",
                ],
            ),
            require_responsive_viewport=self._contains_any(
                lowered,
                [
                    "viewport meta",
                    "meta viewport",
                    "<meta name=\"viewport\"",
                    "responsive viewport",
                ],
            ),
            require_consistent_navigation=self._contains_any(
                lowered,
                [
                    "navigasyon menusu tum sayfalarda ayni",
                    "navigasyon menüsü tüm sayfalarda aynı",
                    "tum sayfalar arasinda tutarli bir tasarim ve navigasyon",
                    "tüm sayfalar arasında tutarlı bir tasarım ve navigasyon",
                ],
            ),
            require_single_active_nav=("aktif sayfa vurgulanmali" in lowered) or ("aktif sayfa vurgulanmalı" in lowered),
            require_shared_assets=require_shared_assets,
            require_single_h1=self._contains_any(
                lowered,
                [
                    "tek h1",
                    "single h1",
                    "exactly one h1",
                    "yalnızca bir h1",
                    "yalnizca bir h1",
                ],
            ),
            require_shared_layout_usage=require_shared_layout_usage,
            require_centralized_data_access=require_centralized_data_access,
            require_multi_page=self._contains_any(
                lowered,
                [
                    "multi-page",
                    "cok sayfali",
                    "çok sayfalı",
                    "spa olmayacak",
                    "tek sayfa (spa) olmayacak",
                ],
            ),
        )

    def _extract_required_files(self, request_text: str) -> List[str]:
        files: List[str] = []
        seen = set()

        for scoped_file in self._extract_directory_scoped_files(request_text):
            self._append_unique_file(files, seen, scoped_file)

        for match in self._FILE_RE.finditer(request_text or ""):
            self._append_unique_file(files, seen, match.group(1))
        return files

    def _extract_directory_scoped_files(self, request_text: str) -> List[str]:
        files: List[str] = []
        seen = set()
        directory_stack: List[Tuple[int, str]] = []
        sticky_directory_hint = ""
        allow_plain_scoped_entries = False

        for raw_line in str(request_text or "").splitlines():
            stripped_line = raw_line.strip()
            if not stripped_line:
                # Keep directory scope across cosmetic blank lines so bullet lists
                # like "data/" then blank line then "* users.json" stay scoped.
                continue

            # Section separators (e.g. "---") should end any active scoped-directory block.
            if re.match(r'^[-=]{3,}$', stripped_line):
                sticky_directory_hint = ""
                directory_stack = []
                allow_plain_scoped_entries = False
                continue

            indent = len(raw_line) - len(raw_line.lstrip(" \t"))
            lstripped = raw_line.lstrip(" \t")
            is_list_item = bool(re.match(r'^(?:[-*•]|\d+[.)])\s*', lstripped))
            item = re.sub(r'^(?:[-*•]|\d+[.)])\s*', '', stripped_line).strip().strip('`')
            if not item:
                continue

            while directory_stack and indent <= directory_stack[-1][0]:
                directory_stack.pop()

            normalized_item = self._normalize_file_path(item)
            has_file_reference = bool(self._FILE_RE.search(normalized_item))
            if normalized_item.endswith('/'):
                sticky_directory_hint = normalized_item.rstrip('/')
                directory_stack.append((indent, sticky_directory_hint))
                allow_plain_scoped_entries = True
                continue

            # Bullet prose (without file references) should not keep sticky directory scope.
            # Otherwise, later lines like "index.php'de" can be incorrectly prefixed as data/index.php.
            if is_list_item and (not has_file_reference) and (' ' in item):
                sticky_directory_hint = ""
                directory_stack = []
                allow_plain_scoped_entries = False

            # Plain prose lines (non-list with spaces) should not inherit directory scope.
            # This prevents accidental prefixes like data/functions.php from sentences.
            if not is_list_item and ' ' in item:
                sticky_directory_hint = ""
                directory_stack = []
                allow_plain_scoped_entries = False

            turkish_dir_pattern = re.compile(
                r'([a-zA-Z0-9_-]+)(?:\s+klas[oö]r[uü]nde|\s+dizininde|\s+[iı]çinde)\s*[\"\']?',
                re.IGNORECASE
            )
            dir_match = turkish_dir_pattern.search(item)
            if dir_match:
                temp_dir = dir_match.group(1)
                # Skip cases like "topic.php içinde" where matched token is a file extension fragment.
                if re.search(r'\.[A-Za-z0-9]{1,6}\s+(?:klas[oö]r[uü]nde|dizininde|[iı]çinde)', item, re.IGNORECASE):
                    dir_match = None
                # Ignore extension-like pseudo-directories.
                if temp_dir.lower() in {'php', 'html', 'htm', 'css', 'js', 'json', 'md', 'txt'}:
                    dir_match = None
            if dir_match:
                temp_dir = dir_match.group(1)
                for match in self._FILE_RE.finditer(normalized_item):
                    value = self._normalize_file_path(match.group(1))
                    if '/' not in value:
                        value = f"{temp_dir}/{value}"
                    self._append_unique_file(files, seen, value)
                continue  

            for match in self._FILE_RE.finditer(normalized_item):
                value = self._normalize_file_path(match.group(1))
                if '/' not in value and directory_stack and (is_list_item or indent > directory_stack[-1][0]):
                    value = f"{directory_stack[-1][1]}/{value}"
                elif '/' not in value and sticky_directory_hint and (is_list_item or allow_plain_scoped_entries):
                    value = f"{sticky_directory_hint}/{value}"
                self._append_unique_file(files, seen, value)

        return files

    def _append_unique_file(self, files: List[str], seen: set, value: str) -> None:
        normalized_value = self._sanitize_required_file_path(value)
        if not normalized_value:
            return
        basename = os.path.basename(normalized_value).lower()
        if '/' not in normalized_value:
            if any(existing.endswith(f"/{basename}") for existing in seen):
                return
        else:
            # If a longer path with the same basename already exists, skip this short alias.
            if any(
                os.path.basename(existing).lower() == basename and existing.count('/') > normalized_value.count('/')
                for existing in seen
            ):
                return
            # Remove any shorter aliases in favor of this more specific path.
            aliases_to_remove = [
                existing
                for existing in seen
                if os.path.basename(existing).lower() == basename and existing.count('/') < normalized_value.count('/')
            ]
            for alias in aliases_to_remove:
                seen.remove(alias)
                files[:] = [existing for existing in files if existing.lower() != alias]
        key = normalized_value.lower()
        if key in seen:
            return
        seen.add(key)
        files.append(normalized_value)

    def _sanitize_required_file_path(self, value: str) -> str:
        normalized = self._normalize_file_path(value)
        if not normalized:
            return ""
        if '://' in normalized or normalized.startswith('//') or re.match(r'^[A-Za-z]:/', normalized):
            return ""

        had_trailing_slash = normalized.endswith('/')
        collapsed = posixpath.normpath(normalized.rstrip('/')) if had_trailing_slash else posixpath.normpath(normalized)
        collapsed = collapsed.replace('\\', '/')
        if collapsed in {'.', ''}:
            return ""
        if collapsed == '..' or collapsed.startswith('../'):
            return ""
        return f"{collapsed}/" if had_trailing_slash else collapsed

    def _normalize_file_path(self, value: str) -> str:
        normalized = str(value or "").strip().strip('`').replace('\\', '/')
        normalized = re.sub(r'/+', '/', normalized)
        while normalized.startswith('./'):
            normalized = normalized[2:]
        if normalized and '://' not in normalized and not re.match(r'^[A-Za-z]:/', normalized) and not normalized.startswith('//'):
            normalized = normalized.lstrip('/')
        return normalized

    def _contains_any(self, text: str, phrases: List[str]) -> bool:
        normalized = self._normalize_text(text)
        return any(self._normalize_text(phrase) in normalized for phrase in phrases)

    def _normalize_text(self, text: str) -> str:
        value = str(text or "").lower()
        value = value.replace("ı", "i").replace("ğ", "g").replace("ü", "u")
        value = value.replace("ş", "s").replace("ö", "o").replace("ç", "c")
        return re.sub(r"\s+", " ", value)

    def _is_likely_page_file(self, path: str) -> bool:
        normalized = self._normalize_file_path(path).lower()
        if not normalized.endswith(self._WEB_PAGE_EXTENSIONS):
            return False
        if normalized.endswith((".html", ".htm")):
            return True

        basename = os.path.splitext(os.path.basename(normalized))[0]
        if basename in self._SUPPORT_FILE_BASENAMES or basename in self._ACTION_SCRIPT_BASENAMES:
            return False

        parent_parts = [part for part in normalized.split('/')[:-1] if part]
        if any(part in self._SUPPORT_DIR_NAMES for part in parent_parts):
            return False

        return True


class WorkspaceSpecValidator:
    _WEB_PAGE_EXTENSIONS = (".html", ".htm", ".php", ".jsp", ".asp", ".aspx", ".jsx", ".tsx", ".vue", ".svelte")
    _INLINE_FRAGMENT_BASENAMES = {
        "header", "footer", "head", "nav", "navbar", "sidebar", "menu",
        "layout", "layouts", "template", "templates", "partial", "partials",
        "include", "includes", "topbar", "bottombar",
    }

    # Trio-deadlock Phase 1: smart-path resolution config.
    # Directories ignored during depth-capped basename search to keep the
    # workspace scan cheap and to avoid matching vendored / build artefacts.
    _SMART_PATH_NOISE_DIRS = frozenset({
        ".git", ".hg", ".svn",
        "node_modules", "bower_components", "vendor",
        ".venv", "venv", "env", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".ruff_cache",
        ".vato_index", "logs",
        "dist", "build", "out", "target", "bin", "obj",
        ".next", ".nuxt", ".cache", "coverage",
        ".idea", ".vscode", "__MACOSX",
    })
    _SMART_PATH_MAX_DEPTH = 5
    _SMART_PATH_MAX_CANDIDATES = 64

    def __init__(self):
        # Per-instance cache for smart-path resolution: keyed by
        # (workspace_root, normalized_requested_path) -> resolved absolute path
        # or sentinel _SMART_PATH_UNRESOLVED if nothing matched.
        self._smart_path_cache: Dict[Tuple[str, str], Optional[str]] = {}

    def validate(
        self,
        spec: RequestSpec,
        read_file: Callable[[str], Optional[str]],
        workspace_root: Optional[str] = None,
    ) -> WorkspaceValidationReport:
        report = WorkspaceValidationReport()
        if not spec or not spec.is_active:
            return report

        self._current_spec = spec
        # Phase 1: workspace_root enables smart-path resolution in _safe_read.
        # Stored as instance attribute so _safe_read can access it without
        # adding parameters to every internal call site.
        self._current_workspace_root = str(workspace_root or "").strip() or None
        try:
            file_contents: Dict[str, str] = {}
            for file_path in spec.required_files:
                content = self._safe_read(read_file, file_path)
                if content is None:
                    report.issues.append(
                        SpecValidationIssue(
                            severity="error",
                            file_path=file_path,
                            message="Required file is missing",
                            suggestion="Create the file before finishing",
                            blocking_stage="final",
                        )
                    )
                    continue
                file_contents[file_path] = content

            # Support multiple file types for multi-page projects
            web_file_contents = {
                path: content
                for path, content in file_contents.items()
                if path.lower().endswith(self._WEB_PAGE_EXTENSIONS)
            }

            page_targets = [
                path for path in (spec.required_html_files or [])
                if path in web_file_contents
            ]
            if not page_targets:
                # Fallback only when no explicit page files are resolvable yet.
                # Exclude support/action/fragment files (functions.php, header.php,
                # logout.php, ...) so HTML-structural rules (single <h1>, viewport,
                # semantic tags, nav links) are not misapplied to non-rendering
                # PHP/JSP/Vue helper files during mid-build states.
                page_targets = [
                    path for path in web_file_contents
                    if self._is_page_like_target(path)
                ]

            page_contents = {
                path: self._build_effective_page_content(path, file_contents)
                for path in page_targets
            }

            if spec.require_multi_page and len(page_contents) < max(2, len(spec.required_html_files)):
                report.issues.append(
                    SpecValidationIssue(
                        severity="error",
                        message="Multi-page requirement is not satisfied; required pages are missing",
                        suggestion="Create every required page before finishing",
                        blocking_stage="final",
                    )
                )

            titles: Dict[str, List[str]] = {}
            nav_signatures: Dict[str, Tuple[str, ...]] = {}
            all_html_classes = set()
            all_html_ids = set()

            for file_path, content in page_contents.items():
                report.issues.extend(self._validate_html_file(spec, file_path, content, file_contents))

                title = self._extract_title(content)
                if title:
                    titles.setdefault(title, []).append(file_path)

                nav_signature = self._normalize_nav_signature(self._extract_nav_signature(content))
                if nav_signature:
                    nav_signatures[file_path] = nav_signature

                classes, ids = self._extract_html_selectors(content)
                all_html_classes.update(classes)
                all_html_ids.update(ids)

            if spec.require_unique_titles:
                for title, files in titles.items():
                    if len(files) > 1:
                        joined = ", ".join(sorted(files))
                        for file_path in files:
                            report.issues.append(
                                SpecValidationIssue(
                                    severity="error",
                                    file_path=file_path,
                                    message=f"Duplicate <title> across pages: '{title}' also used in {joined}",
                                    suggestion="Give every page a unique title",
                                    blocking_stage="final",
                                )
                            )

            if spec.require_consistent_navigation and len(nav_signatures) > 1:
                expected = None
                for file_path in sorted(nav_signatures):
                    signature = nav_signatures[file_path]
                    if expected is None:
                        expected = signature
                        continue
                    if signature != expected:
                        report.issues.append(
                            SpecValidationIssue(
                                severity="error",
                                file_path=file_path,
                                message="Navigation links are inconsistent with other pages",
                                suggestion="Keep the same navigation structure on every page",
                                blocking_stage="final",
                            )
                        )

            shared_js_paths = [path for path in spec.shared_js_files if path in file_contents]
            for js_path in shared_js_paths:
                report.issues.extend(
                    self._validate_shared_js_contract(js_path, file_contents[js_path], all_html_classes, all_html_ids)
                )

            return report
        finally:
            self._current_spec = None

    def _build_effective_page_content(self, file_path: str, file_contents: Dict[str, str], visited: Optional[set] = None) -> str:
        normalized = str(file_path or '').strip()
        content = str(file_contents.get(normalized, '') or '')
        if not content:
            return ""

        seen = set(visited or set())
        if normalized in seen:
            return ""
        seen.add(normalized)

        include_pattern = re.compile(
            r'(?:include|include_once|require|require_once)\s*(?:\(\s*)?["\']([^"\']+)["\']\s*(?:\)\s*)?;',
            re.IGNORECASE,
        )

        def _replace_include(match: re.Match) -> str:
            include_target = str(match.group(1) or '').strip()
            resolved_target = self._resolve_include_path(normalized, include_target, file_contents)
            if not resolved_target:
                return match.group(0)
            target_content = str(file_contents.get(resolved_target, '') or '')
            if not self._should_inline_template_fragment(resolved_target, target_content):
                return match.group(0)
            return self._build_effective_page_content(resolved_target, file_contents, seen)

        return include_pattern.sub(_replace_include, content)

    def _resolve_include_path(self, source_path: str, include_target: str, file_contents: Dict[str, str]) -> str:
        normalized_target = str(include_target or '').strip().replace('\\', '/')
        if not normalized_target:
            return ""
        if any(token in normalized_target for token in ('$', '{', '}', '?>', '<?')):
            return ""

        while normalized_target.startswith('./'):
            normalized_target = normalized_target[2:]

        source_dir = os.path.dirname(str(source_path or '').replace('\\', '/'))
        candidate = os.path.normpath(os.path.join(source_dir, normalized_target)).replace('\\', '/') if source_dir else normalized_target
        if candidate in file_contents:
            return candidate
        if normalized_target in file_contents:
            return normalized_target

        target_basename = os.path.basename(normalized_target).lower()
        for existing_path in file_contents:
            if os.path.basename(str(existing_path or '').replace('\\', '/')).lower() == target_basename:
                return existing_path
        return ""

    def _should_inline_template_fragment(self, file_path: str, content: str) -> bool:
        normalized = str(file_path or '').strip().lower()
        basename = os.path.splitext(os.path.basename(normalized))[0]
        if basename in self._INLINE_FRAGMENT_BASENAMES:
            return True

        text = str(content or '')
        if not text:
            return False

        return bool(re.search(r'<!doctype html|<html\b|<head\b|<body\b|<header\b|<footer\b|<nav\b', text, re.IGNORECASE))

    def _find_inline_fragment_paths(self, source_path: str, content: str, file_contents: Dict[str, str]) -> List[str]:
        text = str(content or '')
        if not text.strip():
            return []

        include_pattern = re.compile(
            r'(?:include|include_once|require|require_once)\s*(?:\(\s*)?["\']([^"\']+)["\']\s*(?:\)\s*)?;',
            re.IGNORECASE,
        )

        matches: List[str] = []
        for match in include_pattern.finditer(text):
            include_target = str(match.group(1) or '').strip()
            resolved_target = self._resolve_include_path(source_path, include_target, file_contents)
            if not resolved_target:
                continue
            target_content = str(file_contents.get(resolved_target, '') or '')
            if not self._should_inline_template_fragment(resolved_target, target_content):
                continue
            if resolved_target not in matches:
                matches.append(resolved_target)
        return matches

    def _validate_html_file(
        self,
        spec: RequestSpec,
        file_path: str,
        content: str,
        file_contents: Dict[str, str],
    ) -> List[SpecValidationIssue]:
        issues: List[SpecValidationIssue] = []
        raw_content = str(file_contents.get(file_path, content) or '')

        if getattr(spec, 'require_shared_layout_usage', False):
            shared_layout_conflict_issue = self._get_shared_layout_conflict_issue(file_path, raw_content, file_contents)
            if shared_layout_conflict_issue is not None:
                issues.append(shared_layout_conflict_issue)

            shared_layout_usage_issue = self._get_shared_layout_usage_issue(spec, file_path, raw_content, file_contents)
            if shared_layout_usage_issue is not None:
                issues.append(shared_layout_usage_issue)

        issues.extend(self._validate_local_file_references(spec, file_path, raw_content, file_contents))

        # Encourage centralized JSON data handling when functions.php exists
        if file_path.lower().endswith('.php') and getattr(spec, 'require_centralized_data_access', False):
            direct_json_issue = self._get_direct_json_access_issue(spec, file_path, raw_content, file_contents)
            if direct_json_issue is not None:
                issues.append(direct_json_issue)

        if getattr(spec, 'require_unique_titles', False) and not self._extract_title(content):
            issues.append(self._issue(file_path, "Missing <title>", "Add a unique page title"))

        if getattr(spec, 'require_meta_description', False) and not re.search(r'<meta[^>]+name=["\']description["\']', content, re.IGNORECASE):
            issues.append(self._issue(file_path, "Missing meta description", "Add a description meta tag", blocking_stage="final"))

        if getattr(spec, 'require_responsive_viewport', False) and not re.search(r'<meta[^>]+name=["\']viewport["\']', content, re.IGNORECASE):
            issues.append(self._issue(file_path, "Missing responsive viewport meta tag", "Add a viewport meta tag"))

        if getattr(spec, 'require_semantic_html', False):
            for tag_name in ("header", "main", "footer"):
                if not re.search(rf'<{tag_name}\b', content, re.IGNORECASE):
                    issues.append(self._issue(file_path, f"Missing semantic <{tag_name}> element", f"Add a <{tag_name}> section"))

        h1_count = len(re.findall(r'<h1\b', content, re.IGNORECASE))
        if getattr(spec, 'require_single_h1', False) and h1_count != 1:
            issues.append(self._issue(file_path, f"Expected exactly one <h1>, found {h1_count}", "Keep a single primary heading"))

        # External CSS/JS links are allowed - no inline-only requirement enforced

        # HTML section placeholders are allowed - will be filled after CSS/JS placeholders

        if getattr(spec, 'require_shared_assets', False):
            issues.extend(self._validate_shared_assets(spec, file_path, content, file_contents))

        # External resource restriction is always OFF (user override)

        if getattr(spec, 'require_multi_page', False):
            issues.extend(self._validate_multi_page_nav_links(file_path, content))

        if getattr(spec, 'require_single_active_nav', False):
            issues.extend(self._validate_nav_active_state(file_path, content))

        return issues

    def _get_shared_layout_conflict_issue(
        self,
        file_path: str,
        raw_content: str,
        file_contents: Dict[str, str],
    ) -> Optional[SpecValidationIssue]:
        return None

    def _get_shared_layout_usage_issue(
        self,
        spec: RequestSpec,
        file_path: str,
        raw_content: str,
        file_contents: Dict[str, str],
    ) -> Optional[SpecValidationIssue]:
        return None

    def _validate_local_file_references(
        self,
        spec: RequestSpec,
        file_path: str,
        raw_content: str,
        file_contents: Dict[str, str],
    ) -> List[SpecValidationIssue]:
        return []

    def _get_direct_json_access_issue(
        self,
        spec: RequestSpec,
        file_path: str,
        raw_content: str,
        file_contents: Dict[str, str],
    ) -> Optional[SpecValidationIssue]:
        return None

    def _validate_shared_assets(
        self,
        spec: RequestSpec,
        file_path: str,
        content: str,
        file_contents: Dict[str, str],
    ) -> List[SpecValidationIssue]:
        issues: List[SpecValidationIssue] = []
        linked_css = self._extract_local_stylesheets(content)
        linked_js = self._extract_local_scripts(content)

        for css_path in spec.shared_css_files:
            if css_path not in linked_css:
                issues.append(self._issue(file_path, f"Missing shared stylesheet reference: {css_path}", "Link the shared CSS file"))
            elif css_path not in file_contents:
                issues.append(self._issue(file_path, f"Shared stylesheet file missing on disk: {css_path}", "Create the shared CSS file"))

        for js_path in spec.shared_js_files:
            if js_path not in linked_js:
                issues.append(self._issue(file_path, f"Missing shared script reference: {js_path}", "Link the shared JavaScript file"))
            elif js_path not in file_contents:
                issues.append(self._issue(file_path, f"Shared script file missing on disk: {js_path}", "Create the shared JavaScript file"))

        return issues

    def _is_page_like_target(self, path: str) -> bool:
        """Whether a web file should receive HTML-structural validation.

        Mirrors RequestSpecCompiler._is_likely_page_file so that the page-target
        fallback excludes support (functions/header/footer/...) and action
        (logout/process/...) files. Pure .html/.htm files are always page-like.
        """
        normalized = str(path or "").strip().replace("\\", "/").lower()
        if not normalized.endswith(self._WEB_PAGE_EXTENSIONS):
            return False
        if normalized.endswith((".html", ".htm")):
            return True

        basename = os.path.splitext(os.path.basename(normalized))[0]
        if (
            basename in RequestSpecCompiler._SUPPORT_FILE_BASENAMES
            or basename in RequestSpecCompiler._ACTION_SCRIPT_BASENAMES
        ):
            return False

        parent_parts = [part for part in normalized.split("/")[:-1] if part]
        if any(part in RequestSpecCompiler._SUPPORT_DIR_NAMES for part in parent_parts):
            return False

        return True

    def _validate_multi_page_nav_links(self, file_path: str, content: str) -> List[SpecValidationIssue]:
        issues: List[SpecValidationIssue] = []
        hrefs = {
            os.path.basename(str(href or '').strip()).lower()
            for href in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\']', content, re.IGNORECASE)
            if str(href or '').strip()
        }
        page_name = os.path.basename(str(file_path or '').strip()).lower()
        if page_name and page_name in hrefs:
            hrefs.discard(page_name)

        if not hrefs:
            issues.append(
                self._issue(
                    file_path,
                    "Missing navigation links to other pages",
                    "Link the other requested pages from the navigation",
                    blocking_stage="final",
                )
            )

        return issues

    def _validate_nav_active_state(self, file_path: str, content: str) -> List[SpecValidationIssue]:
        issues: List[SpecValidationIssue] = []
        nav_html = self._extract_first_nav(content)
        if not nav_html:
            return issues

        allowed_targets = self._get_allowed_active_nav_targets(file_path, nav_html)

        active_anchor_hrefs = []
        for attrs_before, href, attrs_after in re.findall(r'<a\b([^>]*)href=["\']([^"\']+)["\']([^>]*)>', nav_html, re.IGNORECASE):
            attrs = f"{attrs_before} {attrs_after}"
            if re.search(r'class=["\'][^"\']*\bactive\b', attrs, re.IGNORECASE):
                active_anchor_hrefs.append(os.path.basename(href).lower())

        if active_anchor_hrefs:
            if len(active_anchor_hrefs) != 1:
                issues.append(self._issue(file_path, f"Expected exactly one active navigation link, found {len(active_anchor_hrefs)}", "Keep one active nav item"))
            elif active_anchor_hrefs[0] not in allowed_targets:
                if len(allowed_targets) == 1:
                    expected_target = allowed_targets[0]
                else:
                    expected_target = " or ".join(allowed_targets)
                issues.append(
                    self._issue(
                        file_path,
                        f"Active navigation points to {active_anchor_hrefs[0]} instead of {expected_target}",
                        "Highlight only the current page or its parent section",
                    )
                )
            return issues

        active_tokens = re.findall(r'class=["\'][^"\']*\bactive\b', nav_html, re.IGNORECASE)
        if len(active_tokens) != 1:
            issues.append(self._issue(file_path, f"Expected exactly one active navigation item, found {len(active_tokens)}", "Keep one active nav item"))
        return issues

    def _extract_js_dynamic_selectors(self, content: str) -> Tuple[set[str], set[str]]:
        dynamic_classes: set[str] = set()
        dynamic_ids: set[str] = set()

        def _add_class_tokens(raw_value: str) -> None:
            for token in re.split(r"\s+", str(raw_value or "").strip()):
                if re.fullmatch(r"[A-Za-z_][\w-]*", token):
                    dynamic_classes.add(token)

        def _add_id_token(raw_value: str) -> None:
            token = str(raw_value or "").strip()
            if re.fullmatch(r"[A-Za-z_][\w-]*", token):
                dynamic_ids.add(token)

        def _infer_template_expression_tokens(expression: str) -> set[str]:
            inferred: set[str] = set()
            expr = str(expression or "").strip()
            if not expr:
                return inferred

            for literal in re.findall(r"[\"'`]([A-Za-z_][\w-]*)[\"'`]", expr):
                inferred.add(literal)

            identifier_names = {
                match.group(1)
                for match in re.finditer(r"\b([A-Za-z_][\w]*)\b", expr)
                if match.group(1) not in {"true", "false", "null", "undefined", "return", "if", "else"}
            }
            property_names = {
                match.group(1)
                for match in re.finditer(r"\.([A-Za-z_][\w]*)\b", expr)
            }

            for name in identifier_names | property_names:
                for candidate in re.findall(
                    rf"(?:\b{re.escape(name)}\b\s*:|\b{re.escape(name)}\b\s*=)\s*[\"'`]([A-Za-z_][\w-]*)[\"'`]",
                    content,
                ):
                    inferred.add(candidate)

            return inferred

        def _add_template_attribute_tokens(raw_value: str, *, treat_as: str) -> None:
            value = str(raw_value or "")
            static_value = re.sub(r"\$\{.*?\}", " ", value)
            if treat_as == "class":
                _add_class_tokens(static_value)
            else:
                _add_id_token(static_value)

            for expression in re.findall(r"\$\{(.*?)\}", value, re.DOTALL):
                inferred_tokens = _infer_template_expression_tokens(expression)
                if treat_as == "class":
                    for token in inferred_tokens:
                        _add_class_tokens(token)
                else:
                    for token in inferred_tokens:
                        _add_id_token(token)

        for class_value in re.findall(r"class\s*=\s*[\"']([^\"']+)[\"']", content, re.IGNORECASE):
            _add_template_attribute_tokens(class_value, treat_as="class")
        for id_value in re.findall(r"id\s*=\s*[\"']([^\"']+)[\"']", content, re.IGNORECASE):
            _add_template_attribute_tokens(id_value, treat_as="id")

        for args in re.findall(r"\.classList\.(?:add|remove|toggle|replace)\((.*?)\)", content, re.DOTALL):
            for class_name in re.findall(r"[\"']([A-Za-z_][\w-]*)[\"']", args):
                dynamic_classes.add(class_name)

        for class_value in re.findall(r"\.className\s*=\s*[\"'`]([^\"'`]+)[\"'`]", content):
            _add_template_attribute_tokens(class_value, treat_as="class")
        for id_value in re.findall(r"\.id\s*=\s*[\"'`]([A-Za-z_][\w-]*)[\"'`]", content):
            _add_id_token(id_value)

        for attr_name, attr_value in re.findall(
            r"\.setAttribute\(\s*[\"'`](class|id)[\"'`]\s*,\s*[\"'`]([^\"'`]+)[\"'`]\s*\)",
            content,
            re.IGNORECASE,
        ):
            if attr_name.lower() == "class":
                _add_template_attribute_tokens(attr_value, treat_as="class")
            else:
                _add_template_attribute_tokens(attr_value, treat_as="id")

        return dynamic_classes, dynamic_ids

    def _validate_shared_js_contract(
        self,
        file_path: str,
        content: str,
        all_html_classes: set,
        all_html_ids: set,
    ) -> List[SpecValidationIssue]:
        return []

    def _extract_title(self, content: str) -> str:
        match = re.search(r'<title>(.*?)</title>', content, re.IGNORECASE | re.DOTALL)
        if not match:
            return ""
        return re.sub(r'\s+', ' ', match.group(1)).strip()

    def _extract_first_nav(self, content: str) -> str:
        match = re.search(r'<nav\b[^>]*>.*?</nav>', content, re.IGNORECASE | re.DOTALL)
        return match.group(0) if match else ""

    def _extract_nav_signature(self, content: str) -> Tuple[str, ...]:
        nav_html = self._extract_first_nav(content)
        if not nav_html:
            return tuple()
        hrefs = []
        for href in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\']', nav_html, re.IGNORECASE):
            hrefs.append(os.path.basename(href.strip()))
        return tuple(hrefs)

    def _normalize_nav_signature(self, signature: Tuple[str, ...]) -> Tuple[str, ...]:
        normalized = tuple(
            os.path.basename(str(href or '').strip()).lower()
            for href in signature
            if str(href or '').strip()
        )
        if 'blog.html' in normalized and 'post.html' in normalized:
            return tuple(href for href in normalized if href != 'post.html')
        return normalized

    def _get_allowed_active_nav_targets(self, file_path: str, nav_html: str) -> Tuple[str, ...]:
        current_file = os.path.basename(str(file_path or '').strip()).lower()
        if not current_file:
            return tuple()

        allowed = [current_file]
        nav_targets = {
            os.path.basename(str(href or '').strip()).lower()
            for href in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\']', nav_html, re.IGNORECASE)
            if str(href or '').strip()
        }

        if current_file == 'post.html' and 'blog.html' in nav_targets:
            allowed.append('blog.html')

        deduped = []
        for href in allowed:
            if href and href not in deduped:
                deduped.append(href)
        return tuple(deduped)

    def _extract_html_selectors(self, content: str) -> Tuple[set, set]:
        html_only = re.sub(r'<style[^>]*>.*?</style>', '', content, flags=re.IGNORECASE | re.DOTALL)
        html_only = re.sub(r'<script[^>]*>.*?</script>', '', html_only, flags=re.IGNORECASE | re.DOTALL)
        classes = set()
        ids = set()
        for value in re.findall(r'class=["\']([^"\']+)["\']', html_only, re.IGNORECASE):
            classes.update(part for part in value.split() if part)
        ids.update(re.findall(r'id=["\']([^"\']+)["\']', html_only, re.IGNORECASE))
        return classes, ids

    def _extract_local_stylesheets(self, content: str) -> List[str]:
        results = []
        for href in re.findall(r'<link\b[^>]*href=["\']([^"\']+)["\']', content, re.IGNORECASE):
            value = href.strip()
            if value.lower().endswith('.css') and not self._is_remote_url(value):
                results.append(os.path.basename(value))
        return results

    def _extract_local_scripts(self, content: str) -> List[str]:
        results = []
        for src in re.findall(r'<script\b[^>]*src=["\']([^"\']+)["\']', content, re.IGNORECASE):
            value = src.strip()
            if value.lower().endswith('.js') and not self._is_remote_url(value):
                results.append(os.path.basename(value))
        return results

    def _extract_external_resource_urls(self, content: str) -> List[str]:
        urls = set()

        # Remote asset loads should be blocked, but ordinary outbound links
        # like GitHub/demo/social <a href> links are allowed.
        asset_patterns = [
            r'<script\b[^>]*src=["\']([^"\']+)["\']',
            r'<img\b[^>]*src=["\']([^"\']+)["\']',
            r'<source\b[^>]*src=["\']([^"\']+)["\']',
            r'<track\b[^>]*src=["\']([^"\']+)["\']',
            r'<iframe\b[^>]*src=["\']([^"\']+)["\']',
            r'<video\b[^>]*poster=["\']([^"\']+)["\']',
            r'<audio\b[^>]*src=["\']([^"\']+)["\']',
        ]
        for pattern in asset_patterns:
            for value in re.findall(pattern, content, re.IGNORECASE):
                if self._is_remote_url(value) and not self._is_allowed_remote_resource_url(value):
                    urls.add(value)

        for tag_match in re.finditer(r'<link\b([^>]*)href=["\']([^"\']+)["\']([^>]*)>', content, re.IGNORECASE):
            attrs = " ".join(part for part in tag_match.groups()[:-1] if part)
            value = tag_match.group(2)
            rel_match = re.search(r'rel=["\']([^"\']+)["\']', attrs, re.IGNORECASE)
            rel_value = (rel_match.group(1).lower() if rel_match else "")
            if not self._is_remote_url(value):
                continue
            if self._is_allowed_remote_resource_url(value):
                continue
            if rel_value:
                if any(token in rel_value for token in ("stylesheet", "preconnect", "preload", "modulepreload", "icon", "manifest", "dns-prefetch", "apple-touch-icon")):
                    urls.add(value)
                    continue
            if value.lower().endswith((".css", ".js", ".woff", ".woff2", ".ttf", ".otf", ".ico", ".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
                urls.add(value)

        for value in re.findall(r'url\(["\']?([^"\')]+)', content, re.IGNORECASE):
            if self._is_remote_url(value) and not self._is_allowed_remote_resource_url(value):
                urls.add(value)
        return sorted(urls)

    def _is_allowed_remote_resource_url(self, value: str) -> bool:
        lowered = str(value or '').strip().lower()
        if not lowered or not self._is_remote_url(lowered):
            return False

        spec = getattr(self, '_current_spec', None)
        if not spec:
            return False

        if getattr(spec, 'allow_google_fonts', False):
            if 'fonts.googleapis.com' in lowered or 'fonts.gstatic.com' in lowered:
                return True

        return False

    def _is_remote_url(self, value: str) -> bool:
        lowered = str(value or '').strip().lower()
        if not lowered:
            return False
        if lowered.startswith(('data:', 'mailto:', 'tel:', '#', 'javascript:', 'blob:')):
            return False
        if lowered.startswith(('http://', 'https://', '//')):
            return True
        return False

    def _issue(self, file_path: str, message: str, suggestion: str = "", blocking_stage: str = "task") -> SpecValidationIssue:
        return SpecValidationIssue(
            severity="error",
            file_path=file_path,
            message=message,
            suggestion=suggestion,
            blocking=True,
            blocking_stage=blocking_stage,
        )

    def _safe_read(self, read_file: Callable[[str], Optional[str]], file_path: str) -> Optional[str]:
        try:
            content = read_file(file_path)
        except Exception:
            content = None
        if content is not None:
            return content

        # Fallback for workspace/ prefix mismatch: users may refer to projectB/posts.json
        # while the file is actually written under workspace/projectB/posts.json.
        norm = str(file_path or '').strip().replace('\\', '/').lower()
        if not norm.startswith('workspace/'):
            try:
                content = read_file(os.path.join('workspace', str(file_path or '')))
            except Exception:
                content = None
            if content is not None:
                return content
        if norm.startswith('workspace/'):
            try:
                content = read_file(str(file_path or '')[10:].lstrip('/\\'))
            except Exception:
                content = None
            if content is not None:
                return content

        # Fallback for common subdirectory prefixes (e.g. app/core.php when spec expects core.php)
        if not norm.startswith(('app/', 'src/', 'lib/', 'core/')):
            for subdir in ('app', 'src', 'lib', 'core'):
                try:
                    content = read_file(os.path.join(subdir, str(file_path or '')))
                except Exception:
                    content = None
                if content is not None:
                    return content

        spec = getattr(self, '_current_spec', None)
        if not spec:
            return None

        normalized_target = str(file_path or '').strip().replace('\\', '/').lower().lstrip('/')
        basename = os.path.basename(normalized_target)
        if not basename:
            return None

        for candidate in (getattr(spec, 'required_files', []) or []):
            normalized_candidate = str(candidate or '').strip().replace('\\', '/').lower()
            if os.path.basename(normalized_candidate) != basename or normalized_candidate == normalized_target:
                continue
            try:
                content = read_file(candidate)
            except Exception:
                content = None
            if content is not None:
                return content

        # Fallback for prompts that refer to bare JSON names (users.json, topics.json)
        # while files are actually scoped under data/.
        if '/' not in normalized_target and basename.endswith('.json'):
            data_candidate = f"data/{basename}"
            try:
                content = read_file(data_candidate)
            except Exception:
                content = None
            if content is not None:
                return content

        # ── Trio-deadlock Phase 1: smart workspace-wide path resolution ──
        # If the file still cannot be found via the legacy fallbacks above,
        # perform a depth-capped basename + suffix search across the workspace.
        # This handles requests like "data/topics.json" that the model wrote
        # under "projects/forum/data/topics.json" (context-aware nesting).
        smart_path = self._smart_resolve_path(file_path)
        if smart_path is not None:
            try:
                content = read_file(smart_path)
            except Exception:
                content = None
            if content is not None:
                return content
        return None

    def _smart_resolve_path(self, file_path: str) -> Optional[str]:
        """Find an existing file matching `file_path` by suffix anywhere in the
        workspace (depth-capped). Returns a path relative to workspace_root
        suitable for passing to the `read_file` callback, or None if no match.

        Resolution rules:
        - The requested path is normalized to forward slashes and lowercased.
        - We do an os.walk of the workspace root, skipping `_SMART_PATH_NOISE_DIRS`
          and cutting off at `_SMART_PATH_MAX_DEPTH`.
        - A candidate file matches if the *requested suffix* equals the tail of
          the candidate's workspace-relative path (case-insensitive).
          Example: requested `data/topics.json` matches
          `projects/forum/data/topics.json` (suffix match) but NOT
          `unrelated/topics.json` (suffix `data/topics.json` not satisfied).
        - When the requested path is a bare basename, suffix match degrades to
          a basename match.
        - Among multiple candidates we prefer the shallowest (fewest path
          components) to bias toward the most obvious location.
        - Successful resolutions are cached per `(workspace_root, normalized_request)`
          so repeated validations are O(1). Negative results are NOT cached so that
          files created after the first check are still discoverable.
        """
        root = getattr(self, '_current_workspace_root', None)
        if not root or not file_path:
            return None
        try:
            if not os.path.isdir(root):
                return None
        except Exception:
            return None

        normalized_request = str(file_path or '').strip().replace('\\', '/').lower().lstrip('/')
        if not normalized_request:
            return None

        cache_key = (str(root), normalized_request)
        if cache_key in self._smart_path_cache:
            return self._smart_path_cache[cache_key]

        basename = posixpath.basename(normalized_request)
        if not basename:
            return None

        suffix_parts = normalized_request.split('/')
        # Walk the workspace, capped at MAX_DEPTH, skipping noise dirs.
        candidates: List[str] = []
        try:
            root_abs = os.path.abspath(root)
            for current_root, dirnames, filenames in os.walk(root_abs):
                # Skip noise directories in-place so os.walk does not descend.
                dirnames[:] = [d for d in dirnames if d not in self._SMART_PATH_NOISE_DIRS and not d.startswith('.')]
                # Depth check: how many separators between current_root and root_abs.
                rel = os.path.relpath(current_root, root_abs)
                depth = 0 if rel in ('.', '') else rel.count(os.sep) + 1
                if depth > self._SMART_PATH_MAX_DEPTH:
                    dirnames[:] = []
                    continue
                if basename not in filenames:
                    continue
                rel_path = posixpath.join(rel.replace(os.sep, '/'), basename) if rel not in ('.', '') else basename
                rel_path_lower = rel_path.lower().lstrip('./')
                # Suffix check: candidate's path must end with the requested
                # path's path components (component-aligned, not raw substring).
                candidate_parts = rel_path_lower.split('/')
                if len(candidate_parts) < len(suffix_parts):
                    continue
                tail = candidate_parts[-len(suffix_parts):]
                if tail != suffix_parts:
                    continue
                candidates.append(rel_path)
                if len(candidates) >= self._SMART_PATH_MAX_CANDIDATES:
                    break
        except Exception:
            return None

        if not candidates:
            return None

        # Prefer the shallowest match (fewest path components). Stable sort
        # keeps insertion order for ties so behavior is deterministic.
        candidates.sort(key=lambda p: (p.count('/'), len(p)))
        resolved = candidates[0]
        self._smart_path_cache[cache_key] = resolved
        return resolved