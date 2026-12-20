import os
import logging
import hashlib
import psutil
from typing import Any


def _build_write_error_metadata(
    metadata_out: dict[str, Any] | None,
    file_path: str,
    error_type: str,
    error_message: str,
    content: str,
    target_encoding: str,
    newline_style: str,
    atomic: bool,
    backup: bool,
) -> None:
    if metadata_out is None:
        return
    _content = str(content or '')
    _encoding = str(target_encoding or 'utf-8')
    try:
        _attempted_bytes = _content.encode(_encoding)
    except Exception:
        _encoding = 'utf-8'
        _attempted_bytes = _content.encode('utf-8')
    metadata_out.update(
        {
            'resolved_path': str(file_path or ''),
            'encoding': _encoding,
            'newline_style': str(newline_style or ''),
            'atomic': bool(atomic),
            'backup': bool(backup),
            'content_length': len(_content),
            'attempted_content_hash': hashlib.sha256(_attempted_bytes).hexdigest(),
            'error': error_type,
            'message': error_message,
        }
    )


_MISSING_FILE_LOG_COUNTS = {}

class FileManager:
    root_path: str | None
    python_path: str

    def __init__(self, root_path=None):
        self.root_path = os.path.abspath(root_path) if root_path else None
        self.python_path = ""
        self._encoding_cache: dict[str, str] = {}
        self._newline_cache: dict[str, str] = {}
        # Değerler lazy loaded - ilk kullanımda settings'ten alınacak
        self._max_file_size_mb = None
        self._max_memory_usage_percent = None
        self._enable_atomic_write = None
        self._enable_backup = None

    @staticmethod
    def _looks_binary(data: bytes) -> bool:
        if b"\x00" in data:
            return True
        sample = data[:4096]
        if not sample:
            return False
        control = sum(1 for b in sample if b < 9 or (13 < b < 32))
        return (control / len(sample)) > 0.08

    def _detect_text_encoding(self, data: bytes) -> str | None:
        if not data:
            return "utf-8"

        if data.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
        if data.startswith(b"\xff\xfe\x00\x00") or data.startswith(b"\x00\x00\xfe\xff"):
            return "utf-32"
        if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
            return "utf-16"

        try:
            data.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError:
            pass

        try:
            data.decode("cp1254")
            return "cp1254"
        except UnicodeDecodeError:
            pass

        try:
            data.decode("cp1252")
            return "cp1252"
        except UnicodeDecodeError:
            return None

    def _decode_text_bytes(self, data: bytes) -> tuple[str, str] | None:
        encoding = self._detect_text_encoding(data)
        if not encoding:
            return None
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            return None
    
    def _get_settings(self):
        """Lazy loading - settings değerlerini ilk kullanımda al"""
        if self._max_file_size_mb is None:
            try:
                from core.settings_manager import get_setting
                self._max_file_size_mb = get_setting('max_file_size_mb', 50)
                # 🆕 Yükseltilmiş threshold: 98%
                self._max_memory_usage_percent = get_setting('max_memory_usage_percent', 98)
                self._enable_atomic_write = get_setting('enable_atomic_write', True)
                self._enable_backup = get_setting('enable_backup', True)
            except ImportError:
                self._max_file_size_mb = 50
                self._max_memory_usage_percent = 98  # 🆕 98%
                self._enable_atomic_write = True
                self._enable_backup = True
    
    @property
    def max_file_size_mb(self) -> int:
        self._get_settings()
        value = self._max_file_size_mb
        return int(value) if isinstance(value, (int, float)) else 50
    
    @property
    def max_memory_usage_percent(self) -> int:
        self._get_settings()
        value = self._max_memory_usage_percent
        return int(value) if isinstance(value, (int, float)) else 98
    
    @property
    def enable_atomic_write(self) -> bool:
        self._get_settings()
        value = self._enable_atomic_write
        return value if isinstance(value, bool) else True
    
    @property
    def enable_backup(self) -> bool:
        self._get_settings()
        value = self._enable_backup
        return value if isinstance(value, bool) else True

    def check_memory_usage(self) -> bool:
        """Bellek kullanımını kontrol et - yüksekse False döndür"""
        try:
            memory = psutil.virtual_memory()
            # Windows cache/SuperFlush nedeniyle 'percent' surekli yuksek gorunebilir.
            # Gercekten kritik olani 'available / total' oranidir.
            available_percent = (memory.available / memory.total) * 100 if memory.total else 0
            # Settings'ten gelen eşiği kullan (default 98). Property lazy-load eder.
            # Artik bunu "kullanilan yuzde" degil, "en az bu kadar bos olmali" olarak yorumluyoruz.
            threshold = self.max_memory_usage_percent
            if memory.percent > threshold and available_percent < 2:
                logging.warning(f"[SECURITY] High memory usage: {memory.percent}% (threshold: {threshold}%), available: {available_percent:.1f}%")
                return False
            return True
        except Exception as e:
            logging.error(f"[SECURITY] Memory check error: {e}")
            return True  # Kontrol edemezsek devam et

    def check_file_size(self, file_path: str) -> tuple[bool, str]:
        """Dosya boyutunu kontrol et - Returns: (success, error_message)"""
        try:
            size_bytes = os.path.getsize(file_path)
            size_mb = size_bytes / (1024 * 1024)
            if size_mb > self.max_file_size_mb:
                return False, f"[SECURITY] File too large: {size_mb:.1f}MB (limit: {self.max_file_size_mb}MB)"
            return True, ""
        except Exception as e:
            return False, f"[SECURITY] File size check error: {e}"

    def safe_read_file(self, file_path: str) -> tuple[bool, str]:
        """
        Güvenli dosya okuma - varlık ve bellek kontrolü ile
        Returns: (success, content_or_error_message)
        """
        try:
            # Bellek kullanımını kontrol et
            if not self.check_memory_usage():
                logging.warning(f"[EXPLORER] safe_read_file blocked by memory check: {file_path}")
                return False, "[SECURITY] Insufficient system memory"
            
            # Dosya varlığını kontrol et
            if not os.path.exists(file_path):
                return False, f"[SECURITY] File not found: {file_path}"
            
            # Dosya mı kontrol et
            if not os.path.isfile(file_path):
                return False, (
                    f"[SECURITY] Not a file: {file_path}. "
                    "READ_FILE can only read files, not directories. "
                    "Use LIST_FILES on the directory to see its contents, then READ_FILE a specific file inside it."
                )
            
            # Dosya boyutunu kontrol et
            size_ok, size_msg = self.check_file_size(file_path)
            if not size_ok:
                return False, size_msg
            
            # Okuma izni kontrol et
            if not os.access(file_path, os.R_OK):
                return False, f"[SECURITY] Read permission denied: {file_path}"
            
            with open(file_path, "rb") as handle:
                data = handle.read()

            suffix = os.path.splitext(file_path)[1].lower()
            if suffix in {
                ".png",
                ".jpg",
                ".jpeg",
                ".gif",
                ".webp",
                ".ico",
                ".pdf",
                ".zip",
                ".7z",
                ".rar",
                ".exe",
                ".dll",
                ".pyd",
                ".so",
                ".ttf",
                ".otf",
                ".mp3",
                ".mp4",
                ".wav",
            } or self._looks_binary(data):
                return False, f"[SECURITY] Binary file blocked: {file_path}"

            decoded = self._decode_text_bytes(data)
            if not decoded:
                return False, f"[SECURITY] Encoding error: {file_path}"

            content, encoding = decoded
            newline_style = "crlf" if b"\r\n" in data else ("cr" if b"\r" in data else "lf")
            content = content.replace("\r\n", "\n").replace("\r", "\n")
            normalized_path = os.path.realpath(file_path)
            self._encoding_cache[normalized_path] = encoding
            self._newline_cache[normalized_path] = newline_style
            return True, content
                
        except PermissionError:
            return False, f"[SECURITY] Permission denied: {file_path}"
        except UnicodeDecodeError:
            return False, f"[SECURITY] Encoding error: {file_path}"
        except MemoryError:
            return False, "[SECURITY] Insufficient memory"
        except Exception as e:
            return False, f"[SECURITY] File read error: {file_path} - {str(e)}"
    
    def safe_read_system_file(self, file_path: str) -> tuple[bool, str]:
        """
        Sistem dosyaları için özel güvenli okuma
        Özellikle profil dosyaları gibi sistem dosyaları için
        """
        # Windows PowerShell profili için özel kontrol
        if "PowerShell_profile" in file_path or file_path.endswith(".ps1"):
            try:
                import subprocess
                # PowerShell ile dosya varlığını kontrol et
                result = subprocess.run(
                    ["powershell", f"Test-Path '{file_path}'"], 
                    capture_output=True, 
                    text=True,
                    timeout=5
                )
                if result.stdout.strip() != "True":
                    return False, f"PowerShell profili mevcut değil: {file_path}"
            except Exception:
                pass  # PowerShell kontrolü başarısız olursa normal devam et
        
        # Normal güvenli okuma
        return self.safe_read_file(file_path)

    def set_root_path(self, new_path: str) -> bool:
        """Kök dizini değiştirir."""
        if os.path.exists(new_path) and os.path.isdir(new_path):
            self.root_path = os.path.abspath(new_path)
            return True
        return False

    def list_files(self, path: str | None = None, recursive: bool = False) -> list[str]:
        """Proje dizinindeki dosyaları listeler."""
        target_path = path if path else self.root_path
        
        # Eğer proje yoksa boş liste döndür
        if not target_path:
            return []
            
        try:
            if not recursive:
                items = os.listdir(target_path)
                ignored = {'.git', '__pycache__', '.venv', '.idea', '.vscode', '.trae', 'node_modules'}
                return [f for f in items if f not in ignored]
            else:
                # Rekürsif liste (Sadece 3 seviye derinlik, çok büyük projeler için güvenli)
                all_files = []
                for root, dirs, files in os.walk(target_path):
                    # Gizli klasörleri ve ağır klasörleri atla
                    dirs[:] = [d for d in dirs if d not in {'.git', '__pycache__', '.venv', 'node_modules'}]
                    
                    # Göreli yolu hesapla
                    rel_root = os.path.relpath(root, target_path)
                    if rel_root == ".": rel_root = ""
                    
                    for f in files:
                        all_files.append(os.path.join(rel_root, f))
                    
                    # Çok derinleşirse dur (Context penceresi dolmasın)
                    if rel_root.count(os.sep) >= 3:
                        del dirs[:]
                return all_files
        except Exception as e:
            logging.error(f"[SECURITY] File listing error: {e}")
            return []

    def read_file(self, file_path: str) -> str | None:
        """Bir dosyanın içeriğini okur - güvenli versiyon."""
        try:
            if not file_path:
                logging.debug("[EXPLORER] read_file: empty path")
                return None
            if self.root_path:
                resolved = self.resolve_workspace_path(file_path)
                if not resolved:
                    logging.debug(f"[EXPLORER] read_file: resolve_workspace_path returned None for {file_path}")
                    return None
                file_path = resolved
            elif not os.path.isabs(file_path):
                logging.debug(f"[EXPLORER] read_file: non-absolute path without root: {file_path}")
                return None

            # Güvenli okuma metodunu kullan
            success, content = self.safe_read_file(file_path)
            if success:
                return content
            else:
                message = str(content or "")
                if "[SECURITY] File not found:" in message:
                    path_key = os.path.normcase(file_path)
                    seen_count = _MISSING_FILE_LOG_COUNTS.get(path_key, 0)
                    _MISSING_FILE_LOG_COUNTS[path_key] = seen_count + 1
                    # Silently skip missing files; only log when suppression kicks in
                    if seen_count == 3:
                        logging.debug(f"[SECURITY] Repeated missing file suppressed: {file_path}")
                else:
                    logging.debug(f"[EXPLORER] read_file: safe_read_file failed for {file_path} - {message}")
                    logging.warning(f"[SECURITY] File read failed: {message}")
                return None

        except Exception as e:
            logging.error(f"[SECURITY] File read error ({file_path}): {e}")
            return None

    def write_file(self, file_path: str, content: str, metadata_out: dict[str, Any] | None = None) -> bool:
        """Bir dosyaya içerik yazar - GÜVENL VERSYON."""
        # Settings'ten değerleri al
        if metadata_out is not None:
            metadata_out.clear()
        return self.safe_write_file(
            file_path,
            content,
            atomic=self.enable_atomic_write,
            backup=self.enable_backup,
            metadata_out=metadata_out,
        )

    def safe_write_file(self, file_path: str, content: str, atomic: bool = True, backup: bool = True, metadata_out: dict[str, Any] | None = None) -> bool:
        """
        Güvenli dosya yazma - atomic write, backup, disk kontrolü ile
        
        Args:
            file_path: Yazılacak dosya yolu
            content: Yazılacak içerik
            atomic: True ise atomic write kullan (tmp -> rename)
            backup: True ise mevcut dosyanın yedeğini al
        
        Returns:
            bool: Başarılı ise True
        """
        try:
            if not self.root_path or not file_path:
                return False

            resolved_path = self.resolve_workspace_path(file_path)
            if not resolved_path:
                return False
            file_path = resolved_path  # type: ignore[assignment]

            try:
                from core.fast_file_scanner import invalidate_scanner
                invalidate_scanner(file_path)
            except Exception:
                pass

            normalized_path = os.path.realpath(file_path)
            target_encoding = self._encoding_cache.get(normalized_path)
            newline_style = self._newline_cache.get(normalized_path)
            if not target_encoding and os.path.exists(file_path):
                try:
                    with open(file_path, "rb") as handle:
                        existing_bytes = handle.read()
                    target_encoding = self._detect_text_encoding(existing_bytes)
                    if newline_style is None:
                        newline_style = (
                            "crlf"
                            if b"\r\n" in existing_bytes
                            else ("cr" if b"\r" in existing_bytes else "lf")
                        )
                except Exception:
                    target_encoding = None
            if not target_encoding:
                target_encoding = "utf-8"
            if not newline_style:
                newline_style = "lf"

            normalized_content = content.replace("\r\n", "\n").replace("\r", "\n")
            if newline_style == "crlf":
                normalized_content = normalized_content.replace("\n", "\r\n")
            elif newline_style == "cr":
                normalized_content = normalized_content.replace("\n", "\r")
            
            # Dizin varlığını kontrol et ve oluştur
            dir_path = os.path.dirname(file_path)
            if dir_path and not os.path.exists(dir_path):
                try:
                    os.makedirs(dir_path, exist_ok=True)
                    logging.info(f"[SECURITY] Directory created: {dir_path}")
                except Exception as e:
                    logging.error(f"[SECURITY] Directory creation failed: {dir_path} - {e}")
                    return False
            
            # Dizinin yazılabilir olduğunu kontrol et
            if dir_path and not os.access(dir_path, os.W_OK):
                logging.error(f"[SECURITY] Write permission denied: {dir_path}")
                return False
            
            # Disk alanı kontrolü (adaptive buffer)
            try:
                from core.adaptive_config import adaptive_get_int
                _disk_buffer = adaptive_get_int('disk_space_buffer_mb') * 1024 * 1024
            except Exception:
                _disk_buffer = 10 * 1024 * 1024
            try:
                statvfs = getattr(os, 'statvfs', None)
                stat = statvfs(dir_path) if callable(statvfs) else None
                if stat:
                    free_blocks = getattr(stat, 'f_bavail', None)
                    fragment_size = getattr(stat, 'f_frsize', None)
                    if not isinstance(free_blocks, int) or not isinstance(fragment_size, int):
                        raise ValueError("statvfs result missing numeric fields")
                    free_bytes = free_blocks * fragment_size
                    try:
                        content_bytes = len(normalized_content.encode(target_encoding))
                    except Exception:
                        content_bytes = len(normalized_content.encode("utf-8"))
                    if free_bytes < content_bytes + _disk_buffer:
                        logging.error(f"[SECURITY] Insufficient disk space: {file_path}")
                        return False
            except Exception:
                pass  # Windows'ta statvfs olmayabilir
            
            # Mevcut dosyanın yedeğini al
            backup_path = None
            if backup and os.path.exists(file_path):
                backup_path = file_path + '.backup'
                try:
                    import shutil
                    shutil.copy2(file_path, backup_path)
                    logging.info(f"[SECURITY] Backup created: {backup_path}")
                except Exception as e:
                    logging.warning(f"[SECURITY] Backup creation failed: {e}")
            
            # Atomic write veya normal yaz
            if atomic:
                # Geçici dosya oluştur
                temp_file = file_path + '.tmp'
                try:
                    try:
                        normalized_content.encode(target_encoding)
                    except UnicodeEncodeError:
                        target_encoding = "utf-8"
                    with open(temp_file, 'w', encoding=target_encoding, newline="") as f:
                        f.write(normalized_content)
                        f.flush()
                        os.fsync(f.fileno())  # Disk'e yaz
                    
                    # Atomik olarak yer değiştir
                    os.replace(temp_file, file_path)
                    logging.info(f"[SECURITY] Atomic write successful: {file_path}")
                    self._encoding_cache[normalized_path] = target_encoding
                    self._newline_cache[normalized_path] = newline_style
                except Exception as e:
                    # Temp dosyasını temizle
                    if os.path.exists(temp_file):
                        os.remove(temp_file)
                    raise e
            else:
                # Normal yaz
                try:
                    normalized_content.encode(target_encoding)
                except UnicodeEncodeError:
                    target_encoding = "utf-8"
                with open(file_path, 'w', encoding=target_encoding, newline="") as f:
                    f.write(normalized_content)
                    f.flush()
                logging.info(f"[SECURITY] File written: {file_path}")
                self._encoding_cache[normalized_path] = target_encoding
                self._newline_cache[normalized_path] = newline_style
            
            # Başarılı yazmadan sonra yedeği temizle (opsiyonel)
            if backup_path and os.path.exists(backup_path):
                try:
                    os.remove(backup_path)
                except Exception:
                    pass

            # Audit log: content hash for forensics
            try:
                metadata_encoding = str(target_encoding or "utf-8")
                written_bytes = normalized_content.encode(metadata_encoding)
            except Exception:
                metadata_encoding = "utf-8"
                written_bytes = normalized_content.encode(metadata_encoding)
            content_hash = hashlib.sha256(written_bytes).hexdigest()
            if metadata_out is not None:
                metadata_out.update(
                    {
                        'resolved_path': str(file_path),
                        'encoding': metadata_encoding,
                        'newline_style': newline_style,
                        'atomic': bool(atomic),
                        'backup': bool(backup),
                        'content_length': len(normalized_content),
                        'content_hash': content_hash,
                    }
                )

            return True

        except PermissionError as e:
            _resolved_path = str(file_path or '')
            logging.error(f"[SECURITY] Permission error: {_resolved_path}")
            _build_write_error_metadata(
                metadata_out,
                file_path=_resolved_path,
                error_type='PermissionError',
                error_message=str(e),
                content=str(locals().get('normalized_content', content) or ''),
                target_encoding=str(locals().get('target_encoding', 'utf-8') or 'utf-8'),
                newline_style=str(locals().get('newline_style', '') or ''),
                atomic=atomic,
                backup=backup,
            )
            return False
        except OSError as e:
            _resolved_path = str(file_path or '')
            logging.error(f"[SECURITY] I/O error ({_resolved_path}): {e}")
            _build_write_error_metadata(
                metadata_out,
                file_path=_resolved_path,
                error_type='IOError',
                error_message=str(e),
                content=str(locals().get('normalized_content', content) or ''),
                target_encoding=str(locals().get('target_encoding', 'utf-8') or 'utf-8'),
                newline_style=str(locals().get('newline_style', '') or ''),
                atomic=atomic,
                backup=backup,
            )
            return False
        except Exception as e:
            _resolved_path = str(file_path or '')
            logging.error(f"[SECURITY] File write error ({_resolved_path}): {e}")
            _build_write_error_metadata(
                metadata_out,
                file_path=_resolved_path,
                error_type=type(e).__name__,
                error_message=str(e),
                content=str(locals().get('normalized_content', content) or ''),
                target_encoding=str(locals().get('target_encoding', 'utf-8') or 'utf-8'),
                newline_style=str(locals().get('newline_style', '') or ''),
                atomic=atomic,
                backup=backup,
            )
            return False

    def delete_file(self, file_path: str) -> bool:
        """Bir dosyayı güvenli bir şekilde siler."""
        try:
            if not self.root_path or not file_path:
                return False
            resolved_path = self.resolve_workspace_path(file_path)
            if not resolved_path:
                return False
            try:
                from core.fast_file_scanner import invalidate_scanner
                invalidate_scanner(resolved_path)
            except Exception:
                pass
                
            if os.path.exists(resolved_path):
                os.remove(resolved_path)
                return True
            return False
        except Exception as e:
            logging.error(f"[SECURITY] File deletion error ({file_path}): {e}")
            return False

    def _normalize_workspace_relative_path(self, relative_path):
        normalized = str(relative_path or "").strip().replace('\\', os.sep).replace('/', os.sep)
        if not normalized:
            return ""
        drive, _ = os.path.splitdrive(normalized)
        # Paths like '/index.html' or '\\index.html' should be treated as
        # workspace-relative requests, not absolute filesystem targets.
        if drive:
            return normalized
        normalized = normalized.lstrip('\\/')
        while normalized.startswith(f'.{os.sep}'):
            normalized = normalized[2:]
        return normalized

    def _is_explicit_absolute_path(self, file_path: str) -> bool:
        raw = str(file_path or "").strip()
        if not raw:
            return False
        if os.name == 'nt':
            drive, _tail = os.path.splitdrive(raw)
            return bool(drive) and os.path.isabs(raw)
        return os.path.isabs(raw)

    def is_within_workspace_path(self, file_path: str) -> bool:
        if not self.root_path or not file_path:
            return False
        try:
            candidate = os.path.realpath(file_path)
            root_real = os.path.realpath(self.root_path)
            return os.path.commonpath([candidate, root_real]) == root_real
        except (OSError, ValueError):
            return False

    def resolve_workspace_path(self, file_path: str) -> str | None:
        if not self.root_path or not file_path:
            return None

        raw = str(file_path or "").strip()
        if not raw:
            return None

        if not self._is_explicit_absolute_path(raw):
            return self.get_full_path(raw)

        resolved = os.path.realpath(raw)
        if not self.is_within_workspace_path(resolved):
            # Auto-remap heuristic: if the path contains \workspace\ or /workspace/ but escapes
            # the current root, try treating the part after workspace/ as relative to root.
            lower_raw = raw.lower().replace('/', '\\')
            if '\\workspace\\' in lower_raw:
                idx = lower_raw.index('\\workspace\\') + len('\\workspace\\')
                remainder = raw[idx:].lstrip('\\/')
                candidate = self.get_full_path(remainder)
                if candidate and self.is_within_workspace_path(candidate):
                    logging.info(f"[PATH REMAP] Escaped path '{file_path}' auto-remapped to workspace-relative '{candidate}'")
                    return candidate
            logging.error(f"[SECURITY] Path escape blocked in resolve_workspace_path: {file_path}")
            return None
        return resolved

    def get_full_path(self, relative_path: str) -> str | None:
        if not self.root_path or not relative_path:
            return None
        normalized_relative = self._normalize_workspace_relative_path(relative_path)
        if not normalized_relative:
            return None
        full = os.path.realpath(os.path.join(self.root_path, normalized_relative))
        if not self.is_within_workspace_path(full):
            logging.error(f"[SECURITY] Path escape blocked in get_full_path: {relative_path}")
            return None
        return full
