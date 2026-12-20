import subprocess
import signal
import threading
import queue
import os
import platform
import time
import uuid
import re
from collections import deque
from typing import Optional, List
from collections.abc import Callable
import logging

class Terminal:
    def __init__(self, root_path: Optional[str] = None):
        self.root_path = root_path or os.getcwd()
        self.process = None
        # Bounded queues - adaptive size
        try:
            from core.adaptive_config import adaptive_get_int
            _q_size = adaptive_get_int('terminal_queue_size')
        except Exception:
            _q_size = 1000
        self.output_queue = queue.Queue(maxsize=_q_size)
        self.error_queue = queue.Queue(maxsize=_q_size)
        self.is_running = False
        self.output_callback = None
        self.error_callback = None
        self.history = []
        self.current_command = None
        self._command_queue = deque()
        self._command_queue_lock = threading.Lock()
        self._completed_markers = {}
        self._completed_command_metadata = {}
        
        # Ayarlardan değerleri al
        try:
            from core.settings_manager import get_setting
            self.enable_path_escape_protection = get_setting('enable_path_escape_protection', True)
            self.enable_dangerous_command_check = get_setting('enable_dangerous_command_check', True)
        except ImportError:
            self.enable_path_escape_protection = True
            self.enable_dangerous_command_check = True
        
        # Platform-specific shell
        self.shell = self._get_shell()

    @staticmethod
    def _strip_matching_quotes(token: str) -> str:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
            return token[1:-1]
        return token

    @staticmethod
    def _split_command_tokens(command: str) -> List[str]:
        return re.findall(r'"[^"]*"|\'[^\']*\'|\S+', command)

    @staticmethod
    def _powershell_quote(value: str) -> str:
        return "'" + str(value or "").replace("'", "''") + "'"

    @staticmethod
    def _split_unquoted_pipes(command: str) -> List[str]:
        parts = []
        current = []
        in_quote = None

        for char in str(command or ""):
            if char in ('"', "'"):
                if in_quote == char:
                    in_quote = None
                elif in_quote is None:
                    in_quote = char
                current.append(char)
            elif char == '|' and in_quote is None:
                piece = "".join(current).strip()
                if piece:
                    parts.append(piece)
                current = []
            else:
                current.append(char)

        tail = "".join(current).strip()
        if tail:
            parts.append(tail)
        return parts

    @classmethod
    def _extract_echo_fallback(cls, command: str):
        text = str(command or "")
        in_quote = None

        for index in range(len(text) - 1):
            char = text[index]
            if char in ('"', "'"):
                if in_quote == char:
                    in_quote = None
                elif in_quote is None:
                    in_quote = char
                continue

            if char == '|' and text[index + 1] == '|' and in_quote is None:
                left = text[:index].strip()
                right = text[index + 2 :].strip()
                match = re.fullmatch(r'echo\s+(?:"([^"]*)"|\'([^\']*)\')', right, re.IGNORECASE)
                if not match:
                    return text.strip(), None
                message = match.group(1) if match.group(1) is not None else match.group(2)
                return left, message

        return text.strip(), None

    @classmethod
    def _is_windows_switch_token(cls, token: str) -> bool:
        bare = cls._strip_matching_quotes(token)
        if not bare.startswith("/") or len(bare) <= 1:
            return False

        suffix = bare[1:]
        if any(sep in suffix for sep in ("/", "\\", ".")):
            return False

        return bool(re.fullmatch(r"[A-Za-z0-9?]{1,2}(?::[A-Za-z0-9+\-]+)?", suffix))

    @staticmethod
    def _split_unquoted_linebreaks(command: str) -> List[str]:
        segments = []
        current = []
        in_quote = None
        index = 0
        text = str(command or "")

        while index < len(text):
            char = text[index]
            if char in ('"', "'"):
                if in_quote == char:
                    in_quote = None
                elif in_quote is None:
                    in_quote = char
                current.append(char)
                index += 1
                continue

            if char in ('\r', '\n') and in_quote is None:
                segments.append("".join(current))
                current = []
                if char == '\r' and index + 1 < len(text) and text[index + 1] == '\n':
                    index += 1
                index += 1
                continue

            current.append(char)
            index += 1

        segments.append("".join(current))
        return segments

    def _normalize_windows_command_segment(self, command: str) -> str:
        cmd = str(command or "").strip()
        if not cmd:
            return ""

        if cmd.lower().startswith("sudo "):
            cmd = cmd[5:].lstrip()

        def should_normalize_token(token: str) -> bool:
            bare = self._strip_matching_quotes(token)
            if bare.startswith("~"):
                return True
            if "/home/" in bare:
                return True
            if bare.startswith("/"):
                return not self._is_windows_switch_token(bare)
            return False

        def normalize_token(token: str) -> str:
            if not token:
                return token
            quote = ""
            t = token
            if (t[0] == t[-1]) and t[0] in ("'", '"') and len(t) >= 2:
                quote = t[0]
                t = t[1:-1]
            if t.startswith("~"):
                rest = t[1:]
                if rest.startswith("/"):
                    rest = rest[1:]
                t = os.path.join(self.root_path, rest.replace("/", os.sep))
            elif t.startswith("/home/"):
                parts = t.split("/")
                rest = "/".join(parts[3:]) if len(parts) >= 4 else ""
                t = os.path.join(self.root_path, rest.replace("/", os.sep))
            elif t.startswith("/"):
                t = os.path.join(self.root_path, t.lstrip("/").replace("/", os.sep))
            return f"{quote}{t}{quote}" if quote else t

        tokens = self._split_command_tokens(cmd)
        tokens = [normalize_token(t) if should_normalize_token(t) else t for t in tokens]
        cmd = " ".join(tokens)

        lower = cmd.lower()
        if lower.startswith("mkdir -p "):
            cmd = "mkdir " + cmd[len("mkdir -p "):].lstrip()
        elif lower == "mkdir -p":
            cmd = "mkdir"

        tokens = self._split_command_tokens(cmd)
        if tokens and tokens[0].lower() == "ls":
            path = ""
            if len(tokens) >= 2:
                non_flags = [p for p in tokens[1:] if not p.startswith("-")]
                if non_flags:
                    path = " ".join(non_flags)
            cmd = (f'dir "{path}"' if ' ' in path else f'dir {path}').strip() if path else "dir"

        tokens = self._split_command_tokens(cmd)
        if tokens and tokens[0].lower() == "dir":
            switches = {
                self._strip_matching_quotes(token).upper()
                for token in tokens[1:]
                if self._is_windows_switch_token(token)
            }
            paths = [token for token in tokens[1:] if not self._is_windows_switch_token(token)]
            if switches:
                translated = ["Get-ChildItem"]
                if paths:
                    translated.extend(paths)
                if "/S" in switches:
                    translated.append("-Recurse")
                if "/B" in switches:
                    translated.append("-Name")
                cmd = " ".join(translated)

        if lower == "pwd":
            cmd = "cd"

        if "venv" in cmd.lower() and ("scripts" in cmd.lower() or "activate" in cmd.lower()):
            cmd = cmd.replace("/", "\\")
            cmd = cmd.replace("\\", "\\\\")

        parts = []
        current = ""
        in_quote = None
        for char in cmd:
            if char in ('"', "'") and (not in_quote or in_quote == char):
                in_quote = None if in_quote else char
                current += char
            elif char == '&' and not in_quote:
                if current.endswith('&'):
                    parts.append(current[:-1] + ';')
                    current = ""
                else:
                    current += char
            else:
                current += char
        if current:
            parts.append(current)
        return "".join(parts)

    def _normalize_command(self, command: str) -> str:
        system = platform.system().lower()
        if system != "windows":
            return command
        if not command:
            return command
        segments = self._split_unquoted_linebreaks(str(command).strip())
        normalized_segments = [self._normalize_windows_command_segment(segment) for segment in segments]
        return "\n".join(normalized_segments)

    def _get_windows_shell_incompatibility_reason(self, command: str) -> str:
        system = platform.system().lower()
        if system != "windows":
            return ""

        raw = str(command or "").strip()
        if not raw:
            return ""

        lowered = raw.lower()
        tokens = [self._strip_matching_quotes(token).lower() for token in self._split_command_tokens(raw)]
        token_set = set(tokens)

        if '||' in raw:
            return "PowerShell 5 does not support '||'; use if/else or ';' with explicit checks."
        if '2>/dev/null' in lowered or '2>nul' in lowered:
            return "Unix/cmd-style stderr redirection is not valid here; use PowerShell-native error handling such as -ErrorAction SilentlyContinue."
        if 'grep' in token_set:
            return "'grep' is not available in this PowerShell terminal; use Select-String instead."
        if 'head' in token_set:
            return "'head' is not available in this PowerShell terminal; use Select-Object -First instead."
        if 'tail' in token_set:
            return "'tail' is not available in this PowerShell terminal; use Select-Object -Last instead."
        if tokens[:1] == ['find'] and any(flag in token_set for flag in {'-name', '-type', '-maxdepth'}):
            return "GNU find syntax is not supported in this PowerShell terminal; use Get-ChildItem with -Recurse/-Filter instead."
        if tokens[:1] == ['ls'] and any(re.fullmatch(r'-[a-z]{2,}', token) for token in tokens[1:]):
            return "Unix-style ls flags are not supported in this PowerShell terminal; use Get-ChildItem parameters instead."

        return ""

    def _translate_windows_compat_command(self, command: str) -> str:
        system = platform.system().lower()
        if system != "windows":
            return command

        raw = str(command or "").strip()
        if not raw:
            return raw

        cleaned, fallback_message = self._extract_echo_fallback(raw)
        suppress_errors = bool(re.search(r'(?:^|\s)2>\s*(?:/dev/null|nul)\b', cleaned, re.IGNORECASE))
        cleaned = re.sub(r'(?:^|\s)2>\s*(?:/dev/null|nul)\b', ' ', cleaned, flags=re.IGNORECASE).strip()

        segments = self._split_unquoted_pipes(cleaned)
        if not segments:
            return raw

        translated_segments = []
        source = self._translate_windows_pipeline_source(segments[0], suppress_errors=suppress_errors)
        if not source:
            return raw
        translated_segments.append(source)

        for segment in segments[1:]:
            translated = self._translate_windows_pipeline_filter(segment)
            if not translated:
                return raw
            translated_segments.append(translated)

        translated_command = " | ".join(translated_segments)
        if fallback_message is not None:
            translated_command = (
                f"$__vato_output = @(& {{ {translated_command} }}); "
                f"if ($__vato_output.Count -gt 0) {{ $__vato_output }} else {{ Write-Output {self._powershell_quote(fallback_message)} }}"
            )

        return translated_command

    def _translate_windows_pipeline_source(self, segment: str, suppress_errors: bool = False) -> str:
        tokens = self._split_command_tokens(segment)
        if not tokens:
            return ""

        head = self._strip_matching_quotes(tokens[0]).lower()

        if head == 'find':
            return self._translate_windows_find_command(tokens, suppress_errors=suppress_errors)
        if head == 'grep' and any(self._strip_matching_quotes(token).lower() in {'-r', '-R'} for token in tokens[1:]):
            return self._translate_windows_grep_command(tokens, suppress_errors=suppress_errors)
        if head == 'findstr':
            return self._translate_windows_findstr_command(tokens, suppress_errors=suppress_errors)
        if head in {'dir', 'ls'}:
            translated = self._normalize_command(segment)
            if suppress_errors and '-ErrorAction' not in translated:
                translated += ' -ErrorAction SilentlyContinue'
            return translated
        if head in {'get-childitem', 'select-string', 'write-output', 'if'}:
            translated = segment.strip()
            if suppress_errors and translated.lower().startswith(('get-childitem', 'select-string')) and '-ErrorAction' not in translated:
                translated += ' -ErrorAction SilentlyContinue'
            return translated

        return ""

    def _translate_windows_find_command(self, tokens: List[str], suppress_errors: bool = False) -> str:
        search_root = '.'
        name_pattern = ''
        max_depth = None
        file_only = False
        index = 1

        if index < len(tokens) and not self._strip_matching_quotes(tokens[index]).startswith('-'):
            search_root = self._strip_matching_quotes(tokens[index])
            index += 1

        while index < len(tokens):
            token = self._strip_matching_quotes(tokens[index]).lower()
            if token == '-name' and index + 1 < len(tokens):
                name_pattern = self._strip_matching_quotes(tokens[index + 1])
                index += 2
                continue
            if token == '-maxdepth' and index + 1 < len(tokens):
                try:
                    max_depth = int(self._strip_matching_quotes(tokens[index + 1]))
                except Exception:
                    return ""
                index += 2
                continue
            if token == '-type' and index + 1 < len(tokens):
                file_only = self._strip_matching_quotes(tokens[index + 1]).lower() == 'f'
                index += 2
                continue
            return ""

        parts = ['Get-ChildItem']
        if search_root not in {'', '.'}:
            parts.append(self._powershell_quote(search_root))
        if file_only:
            parts.append('-File')
        parts.append('-Recurse')
        if max_depth is not None:
            parts.extend(['-Depth', str(max_depth)])
        if name_pattern:
            parts.extend(['-Filter', self._powershell_quote(name_pattern)])
        if suppress_errors:
            parts.extend(['-ErrorAction', 'SilentlyContinue'])
        return ' '.join(parts)

    def _translate_windows_grep_command(self, tokens: List[str], suppress_errors: bool = False) -> str:
        includes = []
        invert = False
        recursive = False
        pattern = ''
        search_root = '.'
        index = 1

        while index < len(tokens):
            token = self._strip_matching_quotes(tokens[index])
            lowered = token.lower()
            if lowered in {'-r', '-R'}:
                recursive = True
                index += 1
                continue
            if lowered == '-v':
                invert = True
                index += 1
                continue
            if lowered == '-i':
                index += 1
                continue
            if lowered.startswith('--include='):
                includes.append(self._strip_matching_quotes(token.split('=', 1)[1]))
                index += 1
                continue
            if lowered == '--include' and index + 1 < len(tokens):
                includes.append(self._strip_matching_quotes(tokens[index + 1]))
                index += 2
                continue
            if not pattern:
                pattern = self._strip_matching_quotes(token)
                index += 1
                continue
            search_root = self._strip_matching_quotes(token)
            index += 1

        if not recursive or not pattern:
            return ""

        pattern = pattern.replace(r'\|', '|')

        get_child_parts = ['Get-ChildItem']
        if search_root not in {'', '.'}:
            get_child_parts.append(self._powershell_quote(search_root))
        get_child_parts.extend(['-Recurse', '-File'])
        if includes:
            includes_arg = ', '.join(self._powershell_quote(item) for item in includes)
            get_child_parts.extend(['-Include', includes_arg])
        if suppress_errors:
            get_child_parts.extend(['-ErrorAction', 'SilentlyContinue'])

        select_parts = ['Select-String', '-Pattern', self._powershell_quote(pattern)]
        if invert:
            select_parts.append('-NotMatch')
        if suppress_errors:
            select_parts.extend(['-ErrorAction', 'SilentlyContinue'])

        return f"{' '.join(get_child_parts)} | {' '.join(select_parts)}"

    def _translate_windows_findstr_command(self, tokens: List[str], suppress_errors: bool = False) -> str:
        flags = []
        values = []
        for token in tokens[1:]:
            bare = self._strip_matching_quotes(token)
            if bare.startswith('/'):
                flags.append(bare.lower())
            else:
                values.append(bare)

        if '/v' in flags:
            return ""
        if not values:
            return ""

        pattern = values[0]
        paths = values[1:]
        if not paths:
            return ""

        path_arg = ', '.join(self._powershell_quote(path) for path in paths)
        parts = ['Select-String', '-Path', path_arg, '-Pattern', self._powershell_quote(pattern)]
        if suppress_errors:
            parts.extend(['-ErrorAction', 'SilentlyContinue'])
        return ' '.join(parts)

    def _translate_windows_pipeline_filter(self, segment: str) -> str:
        tokens = self._split_command_tokens(segment)
        if not tokens:
            return ""

        head = self._strip_matching_quotes(tokens[0]).lower()
        if head == 'head' and len(tokens) >= 2:
            count = self._strip_matching_quotes(tokens[1]).lstrip('-')
            return f'Select-Object -First {count}' if count.isdigit() else ''
        if head == 'tail' and len(tokens) >= 2:
            count = self._strip_matching_quotes(tokens[1]).lstrip('-')
            return f'Select-Object -Last {count}' if count.isdigit() else ''
        if head == 'grep':
            invert = False
            pattern = ''
            for token in tokens[1:]:
                bare = self._strip_matching_quotes(token)
                lowered = bare.lower()
                if lowered == '-v':
                    invert = True
                    continue
                if lowered == '-i':
                    continue
                pattern = bare
                break
            if not pattern:
                return ''
            pattern = pattern.replace(r'\|', '|')
            if invert:
                return f'Where-Object {{ $_ -notmatch {self._powershell_quote(pattern)} }}'
            return f'Select-String -Pattern {self._powershell_quote(pattern)}'
        if head == 'findstr':
            flags = [self._strip_matching_quotes(token).lower() for token in tokens[1:] if self._strip_matching_quotes(token).startswith('/')]
            values = [self._strip_matching_quotes(token) for token in tokens[1:] if not self._strip_matching_quotes(token).startswith('/')]
            if not values:
                return ''
            pattern = values[0]
            if '/v' in flags:
                return f'Where-Object {{ $_ -notmatch {self._powershell_quote(pattern)} }}'
            return f'Select-String -Pattern {self._powershell_quote(pattern)}'
        return ''

    def _track_command_marker(self, marker: str, command: str, translated_command: str = "") -> None:
        with self._command_queue_lock:
            # If the read thread has already observed the front command's done marker
            # but not yet popped it, advance the queue now so the next command's output
            # is not attributed to the previous command.
            while self._command_queue:
                front = self._command_queue[0]
                front_marker = front.get('marker')
                if not front_marker or front_marker not in self._completed_markers:
                    break
                self._command_queue.popleft()
                command_key = front.get('command')
                exit_code = self._completed_markers.pop(front_marker, 0)
                queue_for_command = self._completed_command_metadata.get(command_key)
                if queue_for_command is None:
                    queue_for_command = deque()
                    self._completed_command_metadata[command_key] = queue_for_command
                queue_for_command.append({
                    'exit_code': exit_code,
                    'translated_command': front.get('translated_command', ''),
                })
            self._command_queue.append({
                'marker': marker,
                'command': command,
                'translated_command': translated_command,
            })
            self.current_command = self._command_queue[0]['command'] if self._command_queue else command

    def _parse_done_marker(self, marker_line: str):
        match = re.match(r'^(?P<marker>__CMD_DONE_[A-Za-z0-9_]+__)(?:\|(?P<exit_code>-?\d+))?$', str(marker_line or '').strip())
        if not match:
            return None, None
        exit_code = match.group('exit_code')
        return match.group('marker'), int(exit_code) if exit_code is not None else 0

    def _advance_command_marker(self, marker_line: str) -> None:
        marker, exit_code = self._parse_done_marker(marker_line)
        if not marker:
            return

        with self._command_queue_lock:
            self._completed_markers[marker] = exit_code
            if not self._command_queue:
                self.current_command = None
                return

            matched_entry = None
            if self._command_queue[0]['marker'] == marker:
                matched_entry = self._command_queue.popleft()
            else:
                remaining = deque()
                for entry in self._command_queue:
                    if matched_entry is None and entry['marker'] == marker:
                        matched_entry = entry
                        continue
                    remaining.append(entry)
                self._command_queue = remaining

            if matched_entry is not None:
                command_key = matched_entry['command']
                queue_for_command = self._completed_command_metadata.get(command_key)
                if queue_for_command is None:
                    queue_for_command = deque()
                    self._completed_command_metadata[command_key] = queue_for_command
                queue_for_command.append({
                    'exit_code': exit_code,
                    'translated_command': matched_entry.get('translated_command', ''),
                })

            self.current_command = self._command_queue[0]['command'] if self._command_queue else None

    def _consume_completed_marker_exit_code(self, marker: str):
        with self._command_queue_lock:
            return self._completed_markers.pop(marker, None)

    def consume_completed_command_metadata(self, command: str):
        key = str(command or '').strip()
        if not key:
            return {}
        with self._command_queue_lock:
            queue_for_command = self._completed_command_metadata.get(key)
            if not queue_for_command:
                return {}
            metadata = queue_for_command.popleft()
            if not queue_for_command:
                self._completed_command_metadata.pop(key, None)
            return metadata

    def peek_completed_command_metadata(self, command: str) -> dict:
        """Return the next completed metadata for *command* without consuming it.

        This lets UI components observe the terminal outcome (e.g. exit_code)
        without removing the record before ``_finalize_terminal_command`` consumes
        it for the event store / ledger.
        """
        key = str(command or '').strip()
        if not key:
            return {}
        with self._command_queue_lock:
            queue_for_command = self._completed_command_metadata.get(key)
            if not queue_for_command:
                return {}
            return dict(queue_for_command[0])

    def _record_immediate_command_result(self, command: str, message: str, exit_code: int = 1, translated_command: str = ""):
        display_command = str(command or '').strip()
        if not display_command:
            return str(message or '')

        previous_command = self.current_command
        with self._command_queue_lock:
            queue_for_command = self._completed_command_metadata.get(display_command)
            if queue_for_command is None:
                queue_for_command = deque()
                self._completed_command_metadata[display_command] = queue_for_command
            queue_for_command.append({
                'exit_code': int(exit_code),
                'translated_command': translated_command,
            })
            self.current_command = display_command

        try:
            callback = self.error_callback if int(exit_code) != 0 else self.output_callback
            if callback:
                callback(str(message or ''))
        finally:
            with self._command_queue_lock:
                if not self._command_queue:
                    self.current_command = previous_command if previous_command and previous_command != display_command else None

    def _get_shell(self) -> str:
        """Platforma uygun shell'i belirler."""
        system = platform.system().lower()
        if system == "windows":
            return "powershell.exe"
        elif system == "darwin":
            return "/bin/zsh"
        else:
            return "/bin/bash"

    @staticmethod
    def _get_windows_startup_command() -> str:
        """PowerShell oturumunu UTF-8 terminal ve dosya encoding'i ile başlatır."""
        return (
            "$__vatoUtf8 = [System.Text.UTF8Encoding]::new($false); "
            "[Console]::OutputEncoding = $__vatoUtf8; "
            "[Console]::InputEncoding = $__vatoUtf8; "
            "$OutputEncoding = $__vatoUtf8; "
            "$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'; "
            "$PSDefaultParameterValues['Set-Content:Encoding'] = 'utf8'; "
            "$PSDefaultParameterValues['Add-Content:Encoding'] = 'utf8'; "
            "$PSDefaultParameterValues['Get-Content:Encoding'] = 'utf8'"
        )
    
    def set_callbacks(self, output_callback: Optional[Callable[..., None]] = None, error_callback: Optional[Callable[..., None]] = None):
        """Output ve error callback'lerini ayarlar."""
        self.output_callback = output_callback
        self.error_callback = error_callback
    
    def start_terminal(self):
        """Terminal sürecini başlatır."""
        if self.is_running:
            return True
            
        try:
            # Windows için özel ayarlar
            if platform.system().lower() == "windows":
                # UTF-8 encoding ile PowerShell başlat
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                env['PYTHONLEGACYWINDOWSSTDIO'] = '1'
                
                self.process = subprocess.Popen(
                    [
                        self.shell,
                        "-NoLogo",
                        "-NoExit",
                        "-ExecutionPolicy", "Bypass",
                        "-Command",
                        self._get_windows_startup_command()
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    cwd=self.root_path,
                    shell=False,
                    universal_newlines=True,
                    encoding='utf-8',
                    errors='replace',  # Karakter hatalarında yerine koyma
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            else:
                # Linux/Mac için UTF-8
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                
                self.process = subprocess.Popen(
                    [self.shell],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    cwd=self.root_path,
                    encoding='utf-8',
                    errors='replace',
                    env=env
                )
            
            self.is_running = True
            
            # Output ve error dinleyicileri başlat
            threading.Thread(target=self._read_output, daemon=True).start()
            threading.Thread(target=self._read_error, daemon=True).start()
            
            return True
            
        except Exception as e:
            logging.error(f"Terminal başlatma hatası: {e}")
            return False
    
    def stop_terminal(self):
        """Terminal sürecini durdurur."""
        if self.process and self.is_running:
            proc = self.process
            self.is_running = False
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            except Exception as e:
                logging.error(f"[SECURITY] Terminal stop error: {e}")

            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                if proc.stdout:
                    proc.stdout.close()
            except Exception:
                pass
            try:
                if proc.stderr:
                    proc.stderr.close()
            except Exception:
                pass
            
            self.process = None
            with self._command_queue_lock:
                self._command_queue.clear()
                self._completed_markers = {}
                self._completed_command_metadata = {}
                self.current_command = None
    
    def restart_terminal(self) -> bool:
        """Stop/start döngüsü ile terminali yeniden başlatır."""
        if self.is_running:
            self.stop_terminal()
        return self.start_terminal()

    
    def _is_gui_application(self, command: str) -> bool:
        """GUI uygulaması olup olmadığını tespit et"""
        gui_indicators = [
            r'\bpython\w*\s+.*\.py\s*$',  # Python script (likely GUI)
            r'\btkinter\b', r'\bpygame\b', r'\bPyQt\b', r'\bKivy\b',
            r'\bOpenCV\b|\bcv2\b', r'\bmatplotlib\b.*\bshow\b',
            r'\.exe\s*$',  # Windows executable
            r'start\s+',  # Windows start command
            r'open\s+',    # Mac open command
        ]
        for pattern in gui_indicators:
            if re.search(pattern, command, re.IGNORECASE):
                return True
        return False
    
    def execute_command(self, command: str, wait_for_output: bool = True, timeout: Optional[float] = 5.0, progress_callback: Optional[Callable] = None, _: int = 600) -> Optional[str]:
        """Terminalde komut çalıştırır. GUI uygulamaları arka planda çalıştırır."""
        if not self.is_running:
            if not self.start_terminal():
                return None

        raw_command = str(command or "")
        display_command = raw_command.strip() or str(command or '').strip()
        translated_command = self._translate_windows_compat_command(raw_command)

        incompatibility_reason = ""
        if translated_command == raw_command:
            incompatibility_reason = self._get_windows_shell_incompatibility_reason(raw_command)
        if incompatibility_reason:
            message = f"[INCOMPATIBLE COMMAND] {incompatibility_reason} Command: {raw_command}"
            logging.warning(message)
            return self._record_immediate_command_result(display_command, message, exit_code=1)
        
        # [SECURITY] Normalize FIRST, then check — prevents bypass via pre-normalization form
        try:
            command = self._normalize_command(translated_command)
        except Exception as e:
            logging.error(f"[SECURITY] Command normalization error: {e}")
            return self._record_immediate_command_result(display_command, f"[ERROR] Command normalization failed: {e}", exit_code=1, translated_command=translated_command if translated_command != raw_command else "")
        
        # [SECURITY] Dangerous command check (post-normalization)
        if self.is_dangerous_command(command):
            logging.warning(f"[SECURITY] Dangerous command blocked: {command}")
            return self._record_immediate_command_result(display_command, "[BLOCKED] Dangerous command detected and blocked for security.", exit_code=1, translated_command=translated_command if translated_command != raw_command else "")
        
        # [SECURITY] Path escape check (post-normalization)
        if self.is_path_escape_attempt(command):
            logging.warning(f"[SECURITY] Path escape attempt blocked: {command}")
            return self._record_immediate_command_result(display_command, "[BLOCKED] Path escape attempt detected and blocked for security.", exit_code=1, translated_command=translated_command if translated_command != raw_command else "")
        
        # GUI uygulaması kontrolü
        is_gui = self._is_gui_application(command)
        if is_gui:
            logging.info(f"[SECURITY] GUI application detected: {command}")
            # GUI uygulamalarını arka planda çalıştır
            try:
                if platform.system().lower() == "windows":
                    # Windows'ta arka planda başlat - command'i tırnak içine al
                    quoted_command = f'"{command}"' if ' ' in command and not (command.startswith('"') and command.endswith('"')) else command
                    subprocess.Popen(
                        quoted_command,
                        shell=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        cwd=self.root_path
                    )
                else:
                    # Linux/Mac'te arka planda başlat
                    subprocess.Popen(
                        command + " &",
                        shell=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        cwd=self.root_path
                    )
                return "[GUI Application Launched] Program arka planda başlatıldı. GUI penceresi açık."
            except Exception as e:
                logging.error(f"[SECURITY] GUI launch error: {e}")
                return f"[Error] GUI başlatılamadı: {e}"
        
        try:

            # Komutu history'e ekle
            self.history.append({
                'command': display_command or command,
                'translated_command': translated_command if translated_command != raw_command else '',
                'timestamp': time.time(),
                'working_dir': self.root_path
            })

            try:
                while not self.output_queue.empty():
                    self.output_queue.get_nowait()
            except Exception as e:
                logging.debug(f"[SECURITY] Output queue clear error: {e}")
            try:
                while not self.error_queue.empty():
                    self.error_queue.get_nowait()
            except Exception as e:
                logging.debug(f"[SECURITY] Error queue clear error: {e}")
            
            # 🔥 FIX: Her komuttan önce kök dizine dön
            # Bu, önceki komutların CWD değişikliklerinin sonraki komutları etkilemesini engeller
            root_path_normalized = self.root_path.replace('/', os.sep)
            
            # 🔥 CRITICAL: Here-strings (@"..."@) are NOT supported in this environment
            # because they break when combined with cd command
            if platform.system().lower() == "windows" and command.strip().startswith('@"'):
                # Return error with clear guidance
                error_msg = "[ERROR] PowerShell here-strings (@\"...\"@) are not supported. Use Set-Content -Path instead."
                logging.error(error_msg)
                return self._record_immediate_command_result(display_command, error_msg, exit_code=1, translated_command=translated_command if translated_command != raw_command else "")
            
            if platform.system().lower() == "windows":
                command = f'cd "{root_path_normalized}"; {command}'
            else:
                command = f'cd "{root_path_normalized}" && {command}'
            
            send_cmd = command
            done_marker = f"__CMD_DONE_{uuid.uuid4().hex[:12]}__"
            self._track_command_marker(
                done_marker,
                display_command or command,
                translated_command=translated_command if translated_command != raw_command else "",
            )
            if platform.system().lower() == "windows":
                send_cmd = (
                    f'$global:LASTEXITCODE = $null; {command}; '
                    f'$__vato_exit = if ($LASTEXITCODE -is [int]) {{ [int]$LASTEXITCODE }} elseif ($?) {{ 0 }} else {{ 1 }}; '
                    f'Write-Output ""; '
                    f'Write-Output "{done_marker}|$($__vato_exit)"'
                )
            else:
                send_cmd = f'{command}; echo "{done_marker}|$?"'
            
            # 🆕 IMMEDIATE ACKNOWLEDGMENT - Komut çalıştırıldığını hemen bildir
            if progress_callback:
                try:
                    progress_callback(0.5, f"🚀 Running: {command}")
                except Exception as e:
                    logging.debug(f"Acknowledgment callback error: {e}")
            
            # Komutu gönder
            stdin = self.process.stdin if self.process else None
            if stdin is None:
                return None
            stdin.write(send_cmd + '\n')
            stdin.flush()
            
            # 🆕 HEMEN DÖNÜŞ - Komut çalıştırıldı, sonuç için bekleme
            if wait_for_output:
                # Kısa timeout (2 saniye) - hemen acknowledgment
                quick_timeout = min(timeout, 2.0) if timeout else 2.0
                output = []
                errors = []
                start_time = time.time()
                completed_exit_code = None
                
                while True:
                    elapsed = time.time() - start_time
                    
                    # Quick timeout kontrolü
                    if elapsed >= quick_timeout:
                        logging.info(f"[TERMINAL] Quick acknowledgment sent after {elapsed:.1f}s")
                        break
                    
                    # Output'u topla (ama hemen çık)
                    try:
                        while True:
                            line = self.output_queue.get_nowait()
                            if done_marker and done_marker in line:
                                # Ensure metadata is recorded even if _read_output
                                # thread never sees this marker line.
                                self._advance_command_marker(line)
                                done_marker = None
                                break
                            output.append(line)
                            if self.output_callback:
                                self.output_callback(line)
                    except queue.Empty:
                        pass

                    try:
                        while True:
                            err_line = self.error_queue.get_nowait()
                            errors.append(err_line)
                            if self.error_callback:
                                self.error_callback(err_line)
                    except queue.Empty:
                        pass

                    completed_exit_code = self._consume_completed_marker_exit_code(done_marker) if done_marker else None
                    if completed_exit_code is not None:
                        done_marker = None
                    
                    if done_marker is None:
                        break
                        
                    time.sleep(0.05)
                
                # Hemen acknowledgment dön
                combined = []
                combined.extend([l for l in output if l and l.strip()])
                combined.extend([f"STDERR: {l}" for l in errors if l and l.strip()])
                exit_code = self._consume_completed_marker_exit_code(done_marker) if done_marker else completed_exit_code
                if combined:
                    result = "\n".join(combined)
                elif exit_code not in (None, 0):
                    result = f"[Command failed with exit code {exit_code}]"
                else:
                    result = "[Command dispatched; completion pending]"
                if exit_code is not None:
                    result = f"[exit_code={exit_code}] {result}"
                
                # 🆕 AI'a hemen bildir - uzun bekleme yok
                if progress_callback:
                    try:
                        progress_callback(1.0, f"✅ {result[:200]}")  # İlk 200 karakter
                    except Exception as e:
                        logging.debug(f"Result callback error: {e}")
                
                return result
            
            return None
            
        except Exception as e:
            logging.error(f"[SECURITY] Command execution error: {e}")
            return None
    
    def _is_command_running(self) -> bool:
        """Komutun hala çalışıp çalışmadığını kontrol eder."""
        if not self.process:
            return False
        return self.process.poll() is None
    
    def _read_output(self):
        """Terminal output'unu okur."""
        while self.is_running and self.process:
            try:
                stdout = self.process.stdout
                if stdout is None:
                    break
                line = stdout.readline()
                if not line:
                    # EOF reached — exit the loop if the process has finished
                    if not self._is_command_running():
                        break
                    continue
                if line:
                    # UTF-8 karakterlerini düzgün işle
                    try:
                        cleaned_line = line.encode('utf-8', errors='replace').decode('utf-8', errors='replace')
                        cleaned_line = cleaned_line.rstrip()
                        # CMD_DONE marker'ını filtrele - terminal'de görünmesin
                        # 🔥 CRITICAL FIX: When command output lacks a trailing newline,
                        # PowerShell buffers it until the done marker's newline arrives,
                        # merging content + marker into a single line.  We must split
                        # the content before the marker and queue it, otherwise the
                        # entire line (including precious output) is discarded.
                        if "__CMD_DONE_" in cleaned_line:
                            _marker_idx = cleaned_line.index("__CMD_DONE_")
                            _before = cleaned_line[:_marker_idx].rstrip()
                            if _before:
                                self._queue_put_drop_oldest(self.output_queue, _before)
                                if self.output_callback:
                                    self.output_callback(_before)
                            self._advance_command_marker(cleaned_line.strip())
                            continue
                        self._queue_put_drop_oldest(self.output_queue, cleaned_line)
                        if self.output_callback:
                            self.output_callback(cleaned_line)
                    except Exception:
                        # Hata durumunda orijinal satırı kullan
                        original_line = line.rstrip()
                        if "__CMD_DONE_" in original_line:
                            _marker_idx = original_line.index("__CMD_DONE_")
                            _before = original_line[:_marker_idx].rstrip()
                            if _before:
                                self._queue_put_drop_oldest(self.output_queue, _before)
                                if self.output_callback:
                                    self.output_callback(_before)
                            self._advance_command_marker(original_line.strip())
                            continue
                        self._queue_put_drop_oldest(self.output_queue, original_line)
                        if self.output_callback:
                            self.output_callback(original_line)
            except Exception as e:
                if not self.is_running:
                    break
                logging.error(f"[SECURITY] Output read error: {e}")
                break
    
    def _read_error(self):
        """Terminal error'ını okur."""
        while self.is_running and self.process:
            try:
                stderr = self.process.stderr
                if stderr is None:
                    break
                line = stderr.readline()
                if line:
                    # UTF-8 karakterlerini düzgün işle
                    try:
                        cleaned_line = line.encode('utf-8', errors='replace').decode('utf-8', errors='replace')
                        cleaned_line = cleaned_line.rstrip()
                        self._queue_put_drop_oldest(self.error_queue, cleaned_line)
                        if self.error_callback:
                            self.error_callback(cleaned_line)
                    except Exception:
                        # Hata durumunda orijinal satırı kullan
                        self._queue_put_drop_oldest(self.error_queue, line.rstrip())
                        if self.error_callback:
                            self.error_callback(line.rstrip())
            except Exception as e:
                if not self.is_running:
                    break
                logging.error(f"Error okuma hatası: {e}")
                break

    @staticmethod
    def _queue_put_drop_oldest(target_queue: queue.Queue, item: str) -> None:
        try:
            target_queue.put_nowait(item)
        except queue.Full:
            try:
                target_queue.get_nowait()
            except queue.Empty:
                return
            try:
                target_queue.put_nowait(item)
            except queue.Full:
                return
    
    def change_directory(self, path: str):
        """Çalışma dizinini değiştirir - terminal sürecini yeniden başlatır."""
        if os.path.exists(path) and os.path.isdir(path):
            self.root_path = os.path.abspath(path)
            # Terminal sürecini yeniden başlat (yeni cwd ile)
            if self.is_running:
                self.stop_terminal()
            self.start_terminal()
            return True
        return False
    
    def get_history(self, limit: int = 100) -> List[dict]:
        """Terminal geçmişini döndürür."""
        return self.history[-limit:]
    
    def clear_history(self):
        """Terminal geçmişini temizler."""
        self.history = []
    
    def is_dangerous_command(self, command: str) -> bool:
        """Tehlikeli komutları kontrol eder - AI güvenliği için."""
        # [SECURITY] Güvenlik kontrolü her zaman aktif — settings ile devre dışı bırakılamaz
        dangerous_patterns = [
            'rm -rf /',
            'rm -rf ~',
            'rm -rf .',
            'rm -rf *',
            'rm -rf',           # any rm -rf target
            'rm -r ',           # recursive remove
            'rm -f ',           # forced remove
            'rm ',              # plain rm (PowerShell alias for Remove-Item)
            'del /f /s /q',
            'del /f /s',
            'del /f /q',
            'del /s /q',
            'del ',             # plain del / erase
            'erase ',           # cmd erase
            'rmdir /s /q',
            'rmdir /s',
            'rmdir ',           # plain rmdir
            'rd /s /q',
            'rd /s',
            'rd ',              # plain rd
            'remove-item',      # PowerShell Remove-Item (all forms)
            'ri -recurse',      # PowerShell Remove-Item -Recurse (rm -rf equivalent)
            'ri -force',        # PowerShell Remove-Item -Force
            'ri ',              # PowerShell Remove-Item alias
            'clear-recyclebin', # PowerShell recycle bin wipe
            'format c:',
            'format d:',
            'fdisk',
            'mkfs',
            'shutdown',
            'reboot',
            'halt',
            'poweroff',
            '> /dev/sda',
            'dd if=',
            'chmod 777 /',
            'chown root',
            ':(){',             # fork bomb
            'wget ',            # arbitrary download
            'curl ',            # arbitrary download (with space to allow curl in code)
            'invoke-webrequest', # PowerShell download
            'iex(',             # PowerShell invoke-expression
            'invoke-expression', # PowerShell RCE
            'start-process',    # PowerShell process spawn
            'new-object net.webclient', # PowerShell download
            'downloadstring',   # PowerShell download
            'downloadfile',     # PowerShell download
            'net user ',        # Windows user manipulation
            'reg add ',         # Registry manipulation
            'reg delete ',      # Registry manipulation
            'schtasks ',        # Task scheduler manipulation
            'sc create',        # Service creation
            'sc delete',        # Service deletion
            'bcdedit',          # Boot config
            'cipher /w',        # Secure wipe
            'takeown',          # Take ownership
            '| bash',           # Pipe to shell
            '| sh',             # Pipe to shell
            '| powershell',     # Pipe to PowerShell
            '| cmd',            # Pipe to cmd
            'base64 -d',        # Decode + execute pattern
            'python -c "import os', # Python OS access
            'python3 -c "import os', # Python3 OS access
            'certutil -urlcache',  # Windows download via certutil
            'bitsadmin ',       # Windows download
            'iwr ',             # PowerShell Invoke-WebRequest alias
            'irm ',             # PowerShell Invoke-RestMethod alias
            'icm ',             # PowerShell Invoke-Command alias
            'sal ',             # PowerShell Set-Alias (can redefine commands)
        ]
        
        import re
        command_lower = str(command or "").lower().strip()
        command_lower_unescaped = command_lower.replace("`", "").replace("^", "")
        command_lower_unescaped = command_lower_unescaped.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
        command_lower_unescaped = re.sub(r"\s+", " ", command_lower_unescaped).strip()
        
        # Pattern-based check (include PowerShell escape normalization)
        if any(pattern in command_lower for pattern in dangerous_patterns):
            return True
        if command_lower_unescaped != command_lower and any(pattern in command_lower_unescaped for pattern in dangerous_patterns):
            return True

        # Deletion command detection (any shell: rm, del, erase, rmdir, rd, Remove-Item, ri)
        deletion_cmd_pattern = re.compile(r'\b(rm|del|erase|rmdir|rd|remove-item|ri)\b', re.IGNORECASE)
        if deletion_cmd_pattern.search(command_lower):
            return True
        if command_lower_unescaped != command_lower and deletion_cmd_pattern.search(command_lower_unescaped):
            return True

        # Semicolon/pipe chaining to destructive commands
        if re.search(r'[;|&]\s*(rm|del|erase|rmdir|rd|remove-item|ri|shutdown|reboot|halt)\b', command_lower):
            return True
        if command_lower_unescaped != command_lower and re.search(r'[;|&]\s*(rm|del|erase|rmdir|rd|remove-item|ri|shutdown|reboot|halt)\b', command_lower_unescaped):
            return True
        
        # Encoded command execution (base64, hex)
        if re.search(r'-enc(odedcommand)?\s+[A-Za-z0-9+/=]{20,}', command_lower):
            return True
        if command_lower_unescaped != command_lower and re.search(r'-enc(odedcommand)?\s+[A-Za-z0-9+/=]{20,}', command_lower_unescaped):
            return True

        # icacls: allow read-only / inheritance reset, block elevated permission grants
        if 'icacls' in command_lower:
            # Block grants of Full, Modify, Write, or Read+Execute
            if re.search(r'/(grant|set)\S*\s+.*?:.*?(f|m|w|rx)\b', command_lower):
                return True
            # Block /deny which could lock out access
            if '/deny' in command_lower:
                return True
            # Block /remove which strips permissions
            if '/remove' in command_lower:
                return True
            # Read-only (:R) and inheritance reset are allowed
            return False

        return False
    
    def _is_path_within_root(self, candidate_path: str) -> bool:
        """Return True if candidate_path is contained within self.root_path.

        Mirrors the semantics used by FileManager.is_within_workspace_path:
        realpath + normcase normalization and commonpath comparison.
        Different drives, missing roots, or resolution failures are treated
        as outside the workspace.
        """
        if not self.root_path or not candidate_path:
            return False
        try:
            candidate = os.path.normcase(os.path.realpath(candidate_path))
            root_real = os.path.normcase(os.path.realpath(self.root_path))
            return os.path.commonpath([candidate, root_real]) == root_real
        except (OSError, ValueError):
            return False
    
    def is_path_escape_attempt(self, command: str) -> bool:
        """
        AI path güvenliği - root_path dışına çıkma kontrolü
        AI'nin kendi çalıştığı klasör dışına çıkmasını engelle.
        """
        # [SECURITY] Path koruması her zaman aktif — settings ile devre dışı bırakılamaz
        if not self.root_path:
            return False  # Root path yoksa kontrol yapma
        
        import re
        command_lower = str(command or "").lower().strip()
        command_scan = command_lower.replace("`", "").replace("^", "")
        command_scan = command_scan.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
        command_scan = re.sub(r"\s+", " ", command_scan).strip()
        
        # cd komutlarını kontrol et
        cd_patterns = [
            r'^cd\s+(.+)$',
            r'^chdir\s+(.+)$',
        ]
        
        for pattern in cd_patterns:
            match = re.search(pattern, command_scan)
            if match:
                target_dir = match.group(1).strip().strip('"\'')
                target_dir = target_dir.replace("`", "")
                
                # Mutlak path mi kontrol et
                if os.path.isabs(target_dir):
                    if not self._is_path_within_root(target_dir):
                        logging.warning(f"Path escape attempt detected: {command}")
                        return True
                else:
                    # Relative path - terminal her komut öncesi root_path'e cd yaptığından
                    # hedef root_path üzerinden çözümlenmelidir.
                    try:
                        target_full = os.path.abspath(os.path.join(self.root_path, target_dir))
                        if not self._is_path_within_root(target_full):
                            logging.warning(f"Path escape attempt detected: {command}")
                            return True
                    except Exception:
                        pass
        
        # Doğrudan sistem dizinlerine erişimi engelle
        system_paths = [
            'c:\\windows', 'c:\\program files', 'c:\\programdata',
            '/etc/', '/usr/', '/bin/', '/sbin/', '/lib/',
            '/sys/', '/proc/', '/dev/',
            '%systemroot%', '%windir%', '%programfiles%',
        ]
        
        for sys_path in system_paths:
            if sys_path in command_scan:
                logging.warning(f"System directory access attempt: {command}")
                return True
        
        # [SECURITY] Check all path arguments in any command for escape
        # Catch: type ..\..\..\etc\passwd, copy secret C:\Users\, cat /etc/shadow etc.
        tokens = command_scan.split()
        for token in tokens:
            token_clean = token.strip('"\'')
            if platform.system().lower() == "windows" and self._is_windows_switch_token(token_clean):
                continue
            # Check absolute paths outside root
            if os.path.isabs(token_clean):
                try:
                    if not self._is_path_within_root(token_clean):
                        logging.warning(f"[SECURITY] Path escape via argument: {token_clean}")
                        return True
                except Exception:
                    pass
            # Check relative paths with .. that escape root
            if '..' in token_clean:
                try:
                    resolved = os.path.abspath(os.path.join(self.root_path, token_clean))
                    if not self._is_path_within_root(resolved):
                        logging.warning(f"[SECURITY] Path traversal via argument: {token_clean}")
                        return True
                except Exception:
                    pass
        
        return False
    
    def set_working_directory(self, path: str):
        """Terminal'in working directory'ini değiştirir - terminal sürecini yeniden başlatır."""
        try:
            if os.path.exists(path) and os.path.isdir(path):
                self.root_path = os.path.abspath(path)
                # Terminal sürecini yeniden başlat (yeni cwd ile)
                if self.is_running:
                    self.stop_terminal()
                return bool(self.start_terminal())
        except Exception as e:
            logging.error(f"[SECURITY] Path validation error: {e}")
            return False
        return False
    
    def get_working_directory(self) -> str:
        """Mevcut çalışma dizinini döndürür."""
        return self.root_path
    
    def interrupt_command(self):
        """Çalışan komutu keser (Ctrl+C)."""
        if self.process and self.is_running:
            try:
                self.process.send_signal(signal.SIGINT)
            except Exception:
                # Windows için alternatif
                stdin = self.process.stdin
                if stdin is not None:
                    stdin.write('\x03')
                    stdin.flush()
