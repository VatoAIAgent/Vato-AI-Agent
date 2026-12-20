"""
Language Server Protocol (LSP) Integration
Profesyonel geliştirme deneyimi için LSP desteği
"""

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

@dataclass
class LSPCompletion:
    """LSP completion item"""
    label: str
    kind: int
    detail: str
    documentation: str
    insert_text: str
    priority: int = 5

@dataclass
class LSPDiagnostic:
    """LSP diagnostic item"""
    range: Dict[str, Any]
    severity: int
    message: str
    source: str = "lsp"

class LSPManager:
    """Language Server Protocol Manager"""

    SERVER_OPTIONS = {
        "python": {
            "pylsp": {"command": "pylsp", "args": []},
            "pylsp-ms": {"command": "pylsp-ms", "args": []},
            "jedi-language-server": {"command": "jedi-language-server", "args": []},
        },
        "javascript": {
            "typescript-language-server": {
                "command": "typescript-language-server",
                "args": ["--stdio"],
            },
            "eslint-language-server": {
                "command": "eslint-language-server",
                "args": ["--stdio"],
            },
        },
        "html": {
            "vscode-html-language-server": {
                "command": "vscode-html-language-server",
                "args": ["--stdio"],
            },
        },
        "css": {
            "vscode-css-language-server": {
                "command": "vscode-css-language-server",
                "args": ["--stdio"],
            },
        },
    }

    def __init__(self):
        self.servers: Dict[str, subprocess.Popen] = {}
        self.server_configs: Dict[str, Dict[str, Any]] = {}
        self.server_signatures: Dict[str, tuple[str, tuple[str, ...]]] = {}
        self.opened_documents: Dict[str, set[str]] = {}
        self.document_versions: Dict[str, int] = {}
        self.last_published_diagnostics: Dict[str, List[Dict[str, Any]]] = {}
        self.next_request_id = 1
        self.pending_requests = {}
        self.refresh_settings()

    def refresh_settings(self) -> List[str]:
        """Reload server selections from settings and drop stale server processes."""
        previous_signatures = dict(self.server_signatures)
        self.server_configs = self._build_server_configs()
        self.server_signatures = {
            language: self._config_signature(config)
            for language, config in self.server_configs.items()
        }

        changed_languages = [
            language
            for language, signature in self.server_signatures.items()
            if previous_signatures.get(language) != signature
        ]

        for language in changed_languages:
            if language in self.servers:
                self._dispose_server(language)

        return changed_languages

    def _build_server_configs(self) -> Dict[str, Dict[str, Any]]:
        python_server = "pylsp"
        javascript_server = "typescript-language-server"

        try:
            from core.settings_manager import settings_manager

            python_server = str(settings_manager.get_setting("python_lsp", python_server) or python_server).strip()
            javascript_server = str(
                settings_manager.get_setting("javascript_lsp", javascript_server) or javascript_server
            ).strip()
        except Exception as exc:
            logging.debug(f"LSP settings refresh skipped: {exc}")

        return {
            "python": self._resolve_server_config("python", python_server),
            "javascript": self._resolve_server_config("javascript", javascript_server),
            "html": self._resolve_server_config("html", "vscode-html-language-server"),
            "css": self._resolve_server_config("css", "vscode-css-language-server"),
        }

    @staticmethod
    def _resolve_command_path(command: str) -> Optional[str]:
        resolved = str(command or "").strip()
        if not resolved:
            return None
        if Path(resolved).is_absolute():
            return str(Path(resolved)) if Path(resolved).exists() else None
        return shutil.which(resolved)

    @classmethod
    def describe_server_selection(cls, language: str, selection: str) -> Dict[str, Any]:
        selected = str(selection or "").strip() or cls._default_server_name(language)
        preset = dict(cls.SERVER_OPTIONS.get(language, {}).get(selected, {}))
        command = str(preset.get("command") or selected).strip()
        args = list(preset.get("args") or cls._default_args_for(language, command))
        resolved_path = cls._resolve_command_path(command)
        return {
            "selection": selected,
            "command": command,
            "args": args,
            "available": bool(resolved_path),
            "resolved_path": resolved_path,
        }

    def _resolve_server_config(self, language: str, selection: str) -> Dict[str, Any]:
        description = type(self).describe_server_selection(language, selection)
        return {
            "selection": description["selection"],
            "command": description["command"],
            "args": description["args"],
        }

    @classmethod
    def _default_server_name(cls, language: str) -> str:
        presets = cls.SERVER_OPTIONS.get(language, {})
        if presets:
            return next(iter(presets.keys()))
        return language

    @classmethod
    def _default_args_for(cls, language: str, command: str) -> List[str]:
        server_name = str(command or "").strip().lower()
        if language in {"javascript", "html", "css"}:
            return ["--stdio"]
        if server_name in {"typescript-language-server", "eslint-language-server"}:
            return ["--stdio"]
        return []

    def _config_signature(self, config: Dict[str, Any]) -> tuple[str, tuple[str, ...]]:
        return (
            str(config.get("command") or ""),
            tuple(str(arg) for arg in (config.get("args") or [])),
        )

    def _command_exists(self, command: str) -> bool:
        return bool(self._resolve_command_path(command))

    def _dispose_server(self, language: str):
        process = self.servers.pop(language, None)
        if process is None:
            return

        try:
            if process.stdin:
                process.stdin.close()
        except Exception:
            pass

        try:
            process.terminate()
        except Exception:
            pass

        try:
            process.wait(timeout=1)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
            try:
                process.wait(timeout=1)
            except Exception:
                pass

        self.opened_documents.pop(language, None)
    
    def detect_language_from_file(self, file_path: str) -> str:
        """Detect language from file extension"""
        if not file_path:
            return 'python'
        
        ext = Path(file_path).suffix.lower()
        
        language_map = {
            '.py': 'python',
            '.js': 'javascript',
            '.jsx': 'javascript',
            '.ts': 'javascript',
            '.tsx': 'javascript',
            '.html': 'html',
            '.htm': 'html',
            '.css': 'css',
            '.scss': 'css',
            '.sass': 'css',
            '.less': 'css'
        }
        
        return language_map.get(ext, 'plaintext')

    def _detect_language_id_from_file(self, file_path: str) -> str:
        if not file_path:
            return "python"

        ext = Path(file_path).suffix.lower()
        language_map = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascriptreact",
            ".ts": "typescript",
            ".tsx": "typescriptreact",
            ".html": "html",
            ".htm": "html",
            ".css": "css",
            ".scss": "scss",
            ".sass": "sass",
            ".less": "less",
        }
        return language_map.get(ext, self.detect_language_from_file(file_path))

    def _file_uri(self, file_path: str) -> str:
        try:
            return Path(file_path).expanduser().resolve().as_uri()
        except Exception:
            return f"file://{file_path}"

    def _workspace_uri(self) -> Optional[str]:
        try:
            return Path.cwd().resolve().as_uri()
        except Exception:
            return None

    def _encode_message(self, payload: Dict[str, Any]) -> bytes:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        return header + body

    def _write_message(self, process: subprocess.Popen, payload: Dict[str, Any]):
        if not process.stdin:
            raise RuntimeError("LSP server stdin is unavailable")
        process.stdin.write(self._encode_message(payload))
        process.stdin.flush()

    def _read_message(self, process: subprocess.Popen) -> Optional[Dict[str, Any]]:
        if not process.stdout:
            return None

        headers: Dict[str, str] = {}
        while True:
            line = process.stdout.readline()
            if not line:
                return None

            if line in (b"\r\n", b"\n"):
                if headers:
                    break
                continue

            decoded = line.decode("ascii", "ignore").strip()
            if ":" not in decoded:
                headers = {}
                continue

            key, value = decoded.split(":", 1)
            headers[key.strip().lower()] = value.strip()

        try:
            content_length = int(headers.get("content-length", "0"))
        except Exception:
            content_length = 0

        if content_length <= 0:
            return None

        body = process.stdout.read(content_length)
        if not body or len(body) < content_length:
            return None

        try:
            return json.loads(body.decode("utf-8"))
        except Exception as exc:
            logging.debug(f"LSP response decode failed: {exc}")
            return None

    def _handle_server_message(self, message: Dict[str, Any]):
        if message.get("method") != "textDocument/publishDiagnostics":
            return

        params = message.get("params") or {}
        uri = str(params.get("uri") or "")
        diagnostics = params.get("diagnostics") or []
        if uri:
            self.last_published_diagnostics[uri] = diagnostics

    def _send_request_with_process(
        self,
        process: subprocess.Popen,
        method: str,
        params: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        request_id = self.next_request_id
        self.next_request_id += 1

        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params,
        }
        self.pending_requests[request_id] = method

        self._write_message(process, request)

        while True:
            message = self._read_message(process)
            if message is None:
                self.pending_requests.pop(request_id, None)
                return None

            if message.get("id") == request_id:
                self.pending_requests.pop(request_id, None)
                return message

            self._handle_server_message(message)

    def _send_notification_with_process(self, process: subprocess.Popen, method: str, params: Dict[str, Any]):
        notification = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        self._write_message(process, notification)

    async def _ensure_document_synced(self, language: str, file_path: str, code: str) -> Optional[str]:
        uri = self._file_uri(file_path)
        version = self.document_versions.get(uri, 0) + 1
        self.document_versions[uri] = version

        opened = self.opened_documents.setdefault(language, set())
        if uri not in opened:
            sent = await self.send_notification(
                language,
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": uri,
                        "languageId": self._detect_language_id_from_file(file_path),
                        "version": version,
                        "text": code or "",
                    }
                },
            )
            if sent:
                opened.add(uri)
                return uri
            return None

        await self.send_notification(
            language,
            "textDocument/didChange",
            {
                "textDocument": {
                    "uri": uri,
                    "version": version,
                },
                "contentChanges": [{"text": code or ""}],
            },
        )
        return uri
    
    async def start_server(self, language: str) -> bool:
        """Start LSP server for language"""
        self.refresh_settings()

        if language in self.servers:
            process = self.servers.get(language)
            if process and process.poll() is None:
                return True
            self._dispose_server(language)

        if language not in self.server_configs:
            logging.debug(f"No LSP server configured for {language}")
            return False

        config = self.server_configs[language]

        if not self._command_exists(config['command']):
            logging.debug(
                "LSP server executable not found for %s: %s",
                language,
                config['command'],
            )
            return False

        try:
            process = subprocess.Popen(
                [config['command'], *config['args']],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )

            if not await self._initialize_server(process, language):
                self._dispose_server_process(process)
                return False

            self.servers[language] = process
            return True

        except Exception as e:
            logging.debug(f"Failed to start LSP server for {language}: {e}")
            return False

    def _dispose_server_process(self, process: subprocess.Popen):
        try:
            if process.stdin:
                process.stdin.close()
        except Exception:
            pass

        try:
            process.terminate()
        except Exception:
            pass

        try:
            process.wait(timeout=1)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
            try:
                process.wait(timeout=1)
            except Exception:
                pass
    
    async def _initialize_server(self, process, language: str):
        """Initialize LSP server"""
        response = self._send_request_with_process(
            process,
            "initialize",
            {
                "processId": None,
                "rootUri": self._workspace_uri(),
                "capabilities": {
                    "textDocument": {
                        "completion": {
                            "completionItem": {
                                "snippetSupport": True
                            }
                        },
                        "hover": {
                            "contentFormat": ["markdown", "plaintext"]
                        }
                    }
                }
            },
        )
        if not response or "result" not in response:
            return False

        self._send_notification_with_process(process, "initialized", {})
        return True
    
    async def send_request(self, language: str, method: str, params: Dict) -> Optional[Dict]:
        """Send request to LSP server"""
        if not await self.start_server(language):
            return None

        process = self.servers.get(language)
        if process is None or process.poll() is not None:
            self._dispose_server(language)
            return None

        try:
            return self._send_request_with_process(process, method, params)
        except Exception as e:
            logging.debug(f"LSP request failed: {e}")
            self._dispose_server(language)
            return None

    async def send_notification(self, language: str, method: str, params: Dict) -> bool:
        """Send notification to LSP server without waiting for a response."""
        if not await self.start_server(language):
            return False

        process = self.servers.get(language)
        if process is None or process.poll() is not None:
            self._dispose_server(language)
            return False

        try:
            self._send_notification_with_process(process, method, params)
            return True
        except Exception as exc:
            logging.debug(f"LSP notification failed: {exc}")
            self._dispose_server(language)
            return False
    
    async def get_completions(self, file_path: str, code: str, line: int, character: int) -> List[LSPCompletion]:
        """Get LSP completions"""
        language = self.detect_language_from_file(file_path)

        uri = await self._ensure_document_synced(language, file_path, code)
        if not uri:
            return []

        response = await self.send_request(language, "textDocument/completion", {
            "textDocument": {
                "uri": uri
            },
            "position": {
                "line": line,
                "character": character
            }
        })
        
        completions = []
        if response and "result" in response:
            result = response["result"]
            if isinstance(result, dict):
                items = result.get("items", [])
            else:
                items = result or []
            
            for item in items:
                completion = LSPCompletion(
                    label=item.get("label", ""),
                    kind=item.get("kind", 1),
                    detail=item.get("detail", ""),
                    documentation=self._stringify_documentation(item.get("documentation", "")),
                    insert_text=item.get("insertText", item.get("label", "")),
                    priority=5
                )
                completions.append(completion)
        
        return completions

    def _stringify_documentation(self, documentation: Any) -> str:
        if isinstance(documentation, dict):
            return str(documentation.get("value", ""))
        if documentation is None:
            return ""
        return str(documentation)
    
    async def get_diagnostics(self, file_path: str, code: str) -> List[LSPDiagnostic]:
        """Get LSP diagnostics (errors, warnings)"""
        return self.get_diagnostics_sync(file_path, code)

    def get_diagnostics_sync(self, file_path: str, code: str) -> List[LSPDiagnostic]:
        language = self.detect_language_from_file(file_path)
        if language == "python":
            return self._python_syntax_diagnostics(file_path, code)
        return []

    def _python_syntax_diagnostics(self, file_path: str, code: str) -> List[LSPDiagnostic]:
        if code is None:
            code = ""
        try:
            compile(code, file_path or "<string>", "exec")
            return []
        except SyntaxError as e:
            try:
                line = max(0, int(e.lineno or 1) - 1)
            except Exception:
                line = 0
            try:
                ch = max(0, int(e.offset or 1) - 1)
            except Exception:
                ch = 0
            msg = (e.msg or "SyntaxError").strip()
            return [
                LSPDiagnostic(
                    range={
                        "start": {"line": line, "character": ch},
                        "end": {"line": line, "character": ch + 1},
                    },
                    severity=1,
                    message=msg,
                    source="python",
                )
            ]
    
    async def get_hover(self, file_path: str, line: int, character: int) -> Optional[str]:
        """Get hover information"""
        language = self.detect_language_from_file(file_path)
        uri = self._file_uri(file_path)
        
        response = await self.send_request(language, "textDocument/hover", {
            "textDocument": {
                "uri": uri
            },
            "position": {
                "line": line,
                "character": character
            }
        })
        
        if response and "result" in response:
            contents = response["result"].get("contents", [])
            if contents:
                if isinstance(contents, list):
                    return "\n".join(str(c) for c in contents)
                return str(contents)
        
        return None
    
    async def go_to_definition(self, file_path: str, line: int, character: int) -> Optional[Dict]:
        """Go to definition"""
        language = self.detect_language_from_file(file_path)
        uri = self._file_uri(file_path)
        
        response = await self.send_request(language, "textDocument/definition", {
            "textDocument": {
                "uri": uri
            },
            "position": {
                "line": line,
                "character": character
            }
        })
        
        if response and "result" in response:
            return response["result"]
        
        return None
    
    async def find_references(self, file_path: str, line: int, character: int) -> List[Dict]:
        """Find references"""
        language = self.detect_language_from_file(file_path)
        uri = self._file_uri(file_path)
        
        response = await self.send_request(language, "textDocument/references", {
            "textDocument": {
                "uri": uri
            },
            "position": {
                "line": line,
                "character": character
            }
        })
        
        if response and "result" in response:
            return response["result"]
        
        return []
    
    async def close_document(self, file_path: str):
        """Close document"""
        language = self.detect_language_from_file(file_path)
        uri = self._file_uri(file_path)

        await self.send_notification(language, "textDocument/didClose", {
            "textDocument": {
                "uri": uri
            }
        })

        try:
            self.opened_documents.get(language, set()).discard(uri)
            self.document_versions.pop(uri, None)
            self.last_published_diagnostics.pop(uri, None)
        except Exception:
            pass
    
    async def shutdown_server(self, language: str):
        """Shutdown LSP server"""
        if language in self.servers:
            await self.send_request(language, "shutdown", {})
            await self.send_notification(language, "exit", {})
            self._dispose_server(language)
    
    async def shutdown_all(self):
        """Shutdown all LSP servers"""
        for language in list(self.servers.keys()):
            await self.shutdown_server(language)

# Simple LSP completion fallback (when LSP server is not available)
class SimpleLSPFallback:
    """Simple LSP-like completion without external servers"""
    
    def __init__(self):
        self.python_keywords = [
            "def", "class", "if", "else", "elif", "for", "while", "try", "except",
            "import", "from", "as", "return", "yield", "lambda", "with", "pass",
            "break", "continue", "global", "nonlocal", "assert", "del", "in", "is",
            "and", "or", "not", "True", "False", "None"
        ]
        
        self.javascript_keywords = [
            "function", "var", "let", "const", "if", "else", "for", "while", "do",
            "switch", "case", "default", "break", "continue", "return", "try", "catch",
            "finally", "throw", "new", "this", "typeof", "instanceof", "in", "of",
            "true", "false", "null", "undefined", "async", "await", "class", "extends"
        ]
    
    def get_completions(self, code: str, cursor_pos: int, file_path: str) -> List[LSPCompletion]:
        """Get simple completions"""
        completions = []
        language = LSPManager().detect_language_from_file(file_path)
        
        # Get current word
        current_word = ""
        for i in range(cursor_pos - 1, -1, -1):
            if code[i].isalnum() or code[i] in '_':
                current_word = code[i] + current_word
            else:
                break
        
        # Get keywords
        keywords = []
        if language == 'python':
            keywords = self.python_keywords
        elif language == 'javascript':
            keywords = self.javascript_keywords
        
        # Filter keywords
        for keyword in keywords:
            if keyword.startswith(current_word):
                completions.append(LSPCompletion(
                    label=keyword,
                    kind=1,  # Keyword
                    detail=f"Keyword: {keyword}",
                    documentation=f"Python keyword: {keyword}" if language == 'python' else f"JavaScript keyword: {keyword}",
                    insert_text=keyword,
                    priority=5
                ))
        
        return completions


def get_lsp_server_status(language: str, selection: str) -> Dict[str, Any]:
    """Resolve the command behind a server selection and report whether it is executable now."""
    return LSPManager.describe_server_selection(language, selection)
