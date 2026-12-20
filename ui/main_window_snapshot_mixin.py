from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import tkinter as tk
from typing import Any, Optional

from core.chat_history_manager import ChatHistoryManager
from core.file_write_audit import log_write_file_result
from core.settings_manager import get_app_dir


class MainWindowSnapshotMixin:
    """Snapshot capture, restore, and cleanup helpers for MainWindow."""

    def _collect_referenced_snapshot_ids(self: Any) -> set[str]:
        """Collect snapshot IDs referenced by session chat messages."""
        referenced: set[str] = set()

        def _collect_from_messages(messages: Any) -> None:
            if not isinstance(messages, list):
                return
            for msg in messages:
                if not isinstance(msg, dict):
                    continue
                sid = msg.get('snapshot_id')
                psid = msg.get('post_snapshot_id')
                if isinstance(sid, str) and sid.strip():
                    referenced.add(sid.strip())
                if isinstance(psid, str) and psid.strip():
                    referenced.add(psid.strip())

        try:
            _collect_from_messages(getattr(self, 'chat_messages', []))
        except Exception:
            pass

        try:
            session_root = os.path.dirname(str(getattr(self, 'session_file', '') or '')) or get_app_dir()
            sessions_dir = os.path.join(session_root, "sessions")
            if os.path.isdir(sessions_dir):
                for name in os.listdir(sessions_dir):
                    if not name.endswith('.json'):
                        continue
                    session_path = os.path.join(sessions_dir, name)
                    try:
                        with open(session_path, encoding='utf-8') as handle:
                            data = json.load(handle)
                        _collect_from_messages(data.get('chat_messages', []))
                    except Exception:
                        continue
        except Exception:
            pass

        return referenced

    def _prune_orphan_snapshots(self: Any, source: str = "exit") -> None:
        """Delete snapshot files that are not referenced by any saved chat."""
        try:
            if not os.path.isdir(self.snapshots_dir):
                return

            referenced_ids = self._collect_referenced_snapshot_ids()
            removed = 0

            for name in os.listdir(self.snapshots_dir):
                if not name.endswith('.json'):
                    continue
                snapshot_id = os.path.splitext(name)[0]
                path = os.path.join(self.snapshots_dir, name)

                if snapshot_id in referenced_ids:
                    continue

                try:
                    with open(path, encoding='utf-8') as handle:
                        data = json.load(handle)
                    if isinstance(data, dict) and data:
                        os.remove(path)
                        removed += 1
                    else:
                        os.remove(path)
                        removed += 1
                except Exception:
                    try:
                        os.remove(path)
                        removed += 1
                    except Exception:
                        pass

            if removed:
                logging.info(f"Snapshot prune on {source} removed {removed} orphan file(s)")
        except Exception as error:
            logging.debug(f"Snapshot prune skipped: {error}")

    def _prune_orphan_snapshots_on_exit(self: Any) -> None:
        self._prune_orphan_snapshots(source="exit")

    def _load_snapshot_from_disk(self: Any, snapshot_path: str):
        with open(snapshot_path, encoding='utf-8') as handle:
            payload = json.load(handle)
        return self._normalize_snapshot_payload(payload)

    def _normalize_snapshot_payload(self: Any, payload: Any):
        if not isinstance(payload, dict):
            return None
        if payload.get('_snapshot_format') == 2:
            files = payload.get('files')
            return files if isinstance(files, dict) else {}
        return payload

    def _should_ignore_snapshot_dir(self: Any, dir_name: str) -> bool:
        normalized = str(dir_name or '').strip().lower()
        if not normalized:
            return False

        ignored_dirs = {
            '.git', '__pycache__', 'node_modules', '.idea', '.vscode',
            '.mypy_cache', '.pytest_cache', '.ruff_cache', '.tox', '.nox',
            'logs', 'session_snapshots', 'dist', 'build', 'target', 'out'
        }
        if normalized in ignored_dirs:
            return True
        if normalized in {'venv', 'env', '.venv'} or normalized.startswith('.venv'):
            return True
        if normalized.endswith('site-packages'):
            return True
        if 'backup' in normalized or 'yedek' in normalized:
            return True
        return False

    def _write_snapshot_file_bytes(self: Any, file_path: str, data: bytes, metadata_out: dict[str, Any] | None = None) -> bool:
        temp_path: Optional[str] = None
        try:
            resolved_path = file_path if os.path.isabs(file_path) else self.file_manager.get_full_path(file_path)
            if not isinstance(resolved_path, str) or not resolved_path:
                if metadata_out is not None:
                    metadata_out.update({'resolved_path': str(file_path), 'error': 'InvalidPath', 'message': f"Invalid resolved path for {file_path}"})
                return False
            full_path = resolved_path

            dir_path = os.path.dirname(full_path)
            if dir_path and not os.path.exists(dir_path):
                os.makedirs(dir_path, exist_ok=True)

            temp_path = full_path + '.snapshot_tmp'
            with open(temp_path, 'wb') as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, full_path)
            if metadata_out is not None:
                metadata_out.update({'resolved_path': full_path, 'encoding': 'binary', 'newline_style': 'none', 'atomic': True, 'backup': False, 'content_length': len(data), 'content_hash': hashlib.sha256(data).hexdigest()})
            return True
        except Exception as error:
            logging.error(f"Snapshot binary restore failed ({file_path}): {error}")
            if metadata_out is not None:
                metadata_out.update({'resolved_path': str(file_path), 'encoding': 'binary', 'newline_style': 'none', 'atomic': True, 'backup': False, 'content_length': len(data), 'attempted_content_hash': hashlib.sha256(data).hexdigest(), 'error': type(error).__name__, 'message': str(error)})
            try:
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            return False

    def _is_snapshot_candidate(self: Any, relative_path: str, full_path: str | None = None) -> bool:
        normalized = os.path.normpath(str(relative_path or "")).strip()
        if not normalized:
            return False

        file_name = os.path.basename(normalized).lower()
        _, extension = os.path.splitext(file_name)
        excluded_extensions = {
            '.tmp', '.temp', '.backup', '.bak', '.corrupt', '.cache', '.pyc', '.pyo',
        }
        excluded_names = {'thumbs.db', '.ds_store'}

        if file_name in excluded_names:
            return False

        if extension.lower() in excluded_extensions:
            return False

        return bool(full_path and os.path.isfile(full_path))

    def _is_probably_text_snapshot_file(self: Any, full_path: str) -> bool:
        try:
            with open(full_path, 'rb') as handle:
                sample = handle.read(4096)
        except Exception:
            return False

        if not sample:
            return True
        if b'\x00' in sample:
            return False

        for encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'utf-16-le', 'utf-16-be'):
            try:
                sample.decode(encoding)
                return True
            except UnicodeDecodeError:
                continue

        suspicious_bytes = sum(
            1
            for byte in sample
            if (byte < 32 and byte not in (9, 10, 12, 13)) or byte == 127
        )
        return (suspicious_bytes / max(len(sample), 1)) < 0.10

    def _list_snapshot_files(self: Any):
        root_path = self.file_manager.root_path
        if not root_path:
            return []

        snapshot_files = []

        for root, dirs, files in os.walk(root_path):
            dirs[:] = [d for d in dirs if not self._should_ignore_snapshot_dir(d)]
            rel_root = os.path.relpath(root, root_path)
            if rel_root == ".":
                rel_root = ""

            for file_name in files:
                rel_path = os.path.normpath(os.path.join(rel_root, file_name))
                full_path = self.file_manager.get_full_path(rel_path)
                if not full_path or not os.path.isfile(full_path):
                    continue

                if not self._is_snapshot_candidate(rel_path, full_path=full_path):
                    continue

                size_ok, _size_message = self.file_manager.check_file_size(full_path)
                if not size_ok:
                    continue

                snapshot_files.append(rel_path)

        return snapshot_files

    def _capture_project_snapshot(self: Any):
        import base64

        snapshot = {}
        for relative_path in self._list_snapshot_files():
            full_path = self.file_manager.get_full_path(relative_path)
            if not full_path or not os.path.isfile(full_path):
                continue
            try:
                with open(full_path, 'rb') as handle:
                    content_bytes = handle.read()
            except Exception:
                continue
            snapshot[relative_path] = {
                'kind': 'bytes',
                'encoding': 'base64',
                'content_b64': base64.b64encode(content_bytes).decode('ascii'),
            }
        return snapshot

    def _store_project_snapshot(self: Any):
        try:
            import uuid

            snapshot = self._capture_project_snapshot()
            snapshot_id = str(uuid.uuid4())
            snapshot_path = os.path.join(self.snapshots_dir, f"{snapshot_id}.json")
            with open(snapshot_path, 'w', encoding='utf-8') as snapshot_file:
                json.dump({'_snapshot_format': 2, 'files': snapshot}, snapshot_file, ensure_ascii=False)
            return snapshot_id, len(snapshot)
        except Exception as error:
            logging.warning(f"Failed to store project snapshot: {error}")
            return None, 0

    def _run_workspace_io_in_background(self: Any, work, on_success=None, on_error=None) -> None:
        def worker() -> None:
            error = None
            result = None
            try:
                result = work()
            except Exception as exc:
                error = exc

            def complete() -> None:
                if error is not None:
                    if on_error:
                        on_error(error)
                    else:
                        self._update_chat(f"[WARNING] Workspace operation failed: {error}\n", "warning")
                    return
                if on_success:
                    on_success(result)

            try:
                self._dispatch_to_ui_thread(complete)
            except RuntimeError:
                pass  # Main thread exited, background task skipped

        threading.Thread(target=worker, daemon=True).start()

    def _clear_missing_current_file_state(self: Any, target_file: Optional[str] = None) -> bool:
        current_file = getattr(self, "current_file", None)
        if not current_file:
            return False

        if target_file:
            try:
                current_norm = os.path.normcase(os.path.abspath(str(current_file)))
            except Exception:
                current_norm = os.path.normcase(str(current_file))
            try:
                target_norm = os.path.normcase(os.path.abspath(str(target_file)))
            except Exception:
                target_norm = os.path.normcase(str(target_file))
            if current_norm != target_norm:
                return False

        try:
            current_content = self.file_manager.read_file(current_file)
        except Exception:
            current_content = None

        if current_content is not None:
            return False

        try:
            watcher = getattr(self, "file_watcher", None)
            if watcher and hasattr(watcher, "unregister_open_file"):
                watcher.unregister_open_file(current_file)
        except Exception:
            pass

        try:
            panel_manager = getattr(self, "panel_manager", None)
            if panel_manager and hasattr(panel_manager, "remove_problems_for_file"):
                panel_manager.remove_problems_for_file(current_file)
        except Exception:
            pass

        self._clear_active_editor_file_state(previous_file=current_file, unregister_watcher=False)
        return True

    def _finish_startup_snapshot_restore(self: Any) -> None:
        self._refresh_sidebar_safe()
        self._update_chat("Files restored to last snapshot state.\n", "system")

    def _rebuild_chat_after_restore(
        self: Any,
        end_index,
        prompt_text,
        system_message,
        current_chat_index=None,
        reload_current_file=False,
        clear_todo=False,
    ) -> None:
        if clear_todo:
            self.clear_todo_list()

        safe_end = 0
        try:
            safe_end = int(end_index) + 1
        except Exception:
            safe_end = 0
        safe_end = max(0, min(safe_end, len(self.chat_messages)))
        self.chat_messages = ChatHistoryManager(self.chat_messages[:safe_end])
        if current_chat_index is None:
            self.current_chat_index = None
        else:
            try:
                self.current_chat_index = max(0, min(int(current_chat_index) + 1, len(self.chat_messages)))
            except Exception:
                self.current_chat_index = None

        # Clear AI response caches and session memory so the restored conversation
        # does not replay cached responses from the erased future.
        try:
            ai_engine = getattr(self, 'ai_engine', None)
            if ai_engine is not None:
                if hasattr(ai_engine, 'clear_all_caches'):
                    ai_engine.clear_all_caches()
                if hasattr(ai_engine, 'session_memory') and ai_engine.session_memory is not None:
                    ai_engine.session_memory.clear()
                if hasattr(ai_engine, '_session_memory_last_index'):
                    ai_engine._session_memory_last_index = 0
        except Exception:
            pass

        # 🆕 Modern chat balonlarını temizle
        try:
            if hasattr(self, 'modern_chat') and self.modern_chat:
                self.modern_chat.clear()
        except Exception:
            pass

        # Legacy chat_history temizle (fallback)
        self.chat_history.configure(state="normal")
        self.chat_history.delete("1.0", tk.END)
        self.chat_history.configure(state="disabled")

        # System mesajını SADECE UI'a render et; chat_messages'a ekleme.
        # Böylece session save/load döngüsünde kalıcı olmaz.
        # _update_chat çağrılmıyor çünkü o hem chat_messages'a append eder
        # hem de modern_chat'e doğrudan render eder → sonuç: iki kez görünür.
        try:
            if hasattr(self, 'modern_chat') and self.modern_chat:
                self.modern_chat.add_message(role="system", content=system_message)
        except Exception:
            pass

        # Batch rebuild: tüm mesajları bir kerede oluşturup ekle
        # Bu, her mesaj için ayrı ayrı _update_chat çağırmanın neden olduğu UI donmasını önler.
        try:
            if hasattr(self, 'modern_chat') and self.modern_chat:
                batch_items = self._build_chat_batch_items_for_ui(self.chat_messages)
                self.modern_chat.add_messages_batch(batch_items)
            else:
                # Fallback: modern_chat yoksa eski yöntem (çok nadir)
                for i, msg in enumerate(self.chat_messages):
                    role = msg.get('role', 'unknown')
                    content = msg.get('content') or msg.get('text') or str(msg)
                    if role == "user":
                        tag = "user"
                        msg_id_arg = i
                    elif role in ("system", "error", "warning"):
                        tag = {"system": "system", "error": "error", "warning": "warning"}.get(role, "system")
                        msg_id_arg = -1
                    else:
                        tag = "ai"
                        msg_id_arg = None
                    self._update_chat(f"{content}\n", tag, msg_id_arg)
        except Exception:
            pass

        # 🆕 Modern input'a geri alınan mesajı yaz
        if hasattr(self, 'modern_chat_input') and self.modern_chat_input:
            self.modern_chat_input.input_text.configure(state="normal")
            self.modern_chat_input.set_content(prompt_text)
            self.modern_chat_input.focus()
        else:
            self.chat_entry.configure(state="normal")
            self.chat_entry.delete("1.0", tk.END)
            self.chat_entry.insert("1.0", prompt_text)
            self.chat_entry.configure(text_color=self._chat_normal_fg)
            try:
                lines = int(self.chat_entry.index("end-1c").split(".")[0])
                new_height = min(max(lines * 20 + 20, 50), 200)
                self.chat_entry.configure(height=new_height)
            except Exception:
                pass
            self.chat_entry.focus_set()

        try:
            setattr(self, "_last_detected_intent", {})
        except Exception:
            pass

        try:
            refresh_footer = getattr(self, "_refresh_chat_input_footer", None)
            if callable(refresh_footer):
                refresh_footer()
        except Exception:
            pass

        try:
            enable_chat_input = getattr(self, "_enable_chat_input", None)
            if callable(enable_chat_input):
                enable_chat_input()
            else:
                try:
                    setattr(self, "_chat_input_locked", False)
                except Exception:
                    pass
                try:
                    send_btn = getattr(self, "send_btn", None)
                    if send_btn is not None and hasattr(send_btn, "configure"):
                        send_btn.configure(state="normal")
                except Exception:
                    pass
                try:
                    chat_plus_btn = getattr(self, "chat_plus_btn", None)
                    if chat_plus_btn is not None and hasattr(chat_plus_btn, "configure"):
                        chat_plus_btn.configure(state="normal")
                except Exception:
                    pass
        except Exception:
            pass

        self.after(0, self._refresh_sidebar_safe)

        # Deferred scroll-to-bottom: canvas scroll region henüz hesaplanmamış
        # olabilir (özellikle uzun sohbetlerde). Layout tamamlandıktan sonra en
        # alta kaydır ki kullanıcı son mesajları görsün.
        def _deferred_scroll():
            try:
                if hasattr(self, '_scroll_chat_to_end'):
                    self._scroll_chat_to_end()
            except Exception:
                pass
        self.after(100, _deferred_scroll)

        if reload_current_file and getattr(self, "current_file", None):
            if not self._clear_missing_current_file_state():
                self._on_file_select(self.current_file)

        # Restore sonrası ağır işlemleri erteleyerek UI thread'ini hemen serbest bırak.
        # Bu, özellikle büyük session dosyaları ve/veya uzun chat geçmişi varsa
        # oluşan donmayı (freeze) önler.
        def _deferred_restore_todo():
            try:
                if hasattr(self, '_restore_todo_state_from_chat_messages'):
                    self._restore_todo_state_from_chat_messages()
            except Exception:
                pass
            # Session'ı todo restore'dan SONRA kaydet ki todo state dosyaya yansısın
            try:
                self._save_session()
            except Exception:
                pass

        self.after(50, _deferred_restore_todo)

    def _restore_files_from_snapshot(self: Any, snapshot: dict) -> None:
        import base64

        normalized_snapshot = self._normalize_snapshot_payload(snapshot)
        if not isinstance(normalized_snapshot, dict):
            return
        snapshot = normalized_snapshot

        # Not: snapshot boş olabilir ({}). Bu durumda write-loop no-op olur ama
        # sonraki post-snapshot sweep yine çalışmalı: kullanıcı boş projede chat
        # başlattıysa chat sırasında oluşan dosyalar restore'da silinmeli.
        if len(snapshot) == 0:
            logging.info("Empty snapshot provided to _restore_files_from_snapshot; running post-snapshot sweep only")

        root_path = self.file_manager.root_path
        if not root_path:
            return

        written_ok = []
        written_fail = []
        for filename, content in snapshot.items():
            write_metadata: dict[str, Any] = {}
            if isinstance(content, dict) and content.get('kind') == 'bytes' and content.get('encoding') == 'base64':
                try:
                    raw_content = base64.b64decode(str(content.get('content_b64') or '').encode('ascii'))
                except Exception:
                    raw_content = None
                ok = raw_content is not None and self._write_snapshot_file_bytes(filename, raw_content, metadata_out=write_metadata)
            else:
                ok = self.file_manager.write_file(filename, content, metadata_out=write_metadata)
            log_write_file_result(
                file_path=filename,
                write_metadata=write_metadata,
                success=ok,
                actor='system',
                action='snapshot_restore_write',
                operation_kind='snapshot_restore',
                executor='snapshot_mixin',
            )
            if ok:
                written_ok.append(filename)
            else:
                written_fail.append(filename)

        # Snapshot alındıktan SONRA oluşturulmuş dosyaları temizle. Aksi halde
        # kullanıcı chat'i restore ettiğinde diskte "hayalet" dosyalar kalıyordu.
        # Yalnızca snapshot adayı olan dosyaları siliyoruz; .pyc/.tmp/yedek vs.
        # kullanıcı tarafından oluşturulan farklı türler dokunulmadan kalır.
        removed_extra: list[str] = []
        try:
            snapshot_keys = {os.path.normcase(os.path.normpath(str(key))) for key in snapshot.keys()}
            for rel_path in self._list_snapshot_files():
                normalized = os.path.normcase(os.path.normpath(str(rel_path)))
                if normalized in snapshot_keys:
                    continue
                full_path = self.file_manager.get_full_path(rel_path)
                if not full_path or not os.path.isfile(full_path):
                    continue
                try:
                    os.remove(full_path)
                    removed_extra.append(rel_path)
                except Exception as remove_error:
                    logging.warning(
                        f"Snapshot restore could not remove post-snapshot file {rel_path}: {remove_error}"
                    )
        except Exception as scan_error:
            logging.warning(f"Snapshot restore post-cleanup scan failed: {scan_error}")

        if removed_extra:
            logging.info(
                f"Snapshot restore removed {len(removed_extra)} file(s) created after snapshot"
            )

        # Cleanup orphaned backup artifacts whose base file is no longer in the snapshot.
        # If a file was created after the snapshot and rolled back, its .bak/.backup
        # sibling should not be left behind (e.g. users.json.bak from a test scenario).
        # Backup files for base files that are still in the snapshot are preserved.
        _artifact_suffixes = (".backup", ".bak")
        removed_artifact_backups: list[str] = []
        try:
            snapshot_keys = {os.path.normcase(os.path.normpath(str(key))) for key in snapshot.keys()}
            for root, dirs, files in os.walk(root_path):
                dirs[:] = [d for d in dirs if not self._should_ignore_snapshot_dir(d)]
                rel_root = os.path.relpath(root, root_path)
                if rel_root == ".":
                    rel_root = ""
                for file_name in files:
                    matched_suffix = ""
                    lower_name = file_name.lower()
                    for suffix in _artifact_suffixes:
                        if lower_name.endswith(suffix):
                            matched_suffix = suffix
                            break
                    if not matched_suffix:
                        continue
                    rel_path = os.path.normpath(os.path.join(rel_root, file_name))
                    full_path = self.file_manager.get_full_path(rel_path)
                    if not full_path or not os.path.isfile(full_path):
                        continue
                    base_name = file_name[: -len(matched_suffix)]
                    base_rel_path = os.path.normpath(os.path.join(rel_root, base_name))
                    if os.path.normcase(os.path.normpath(str(base_rel_path))) in snapshot_keys:
                        continue
                    try:
                        os.remove(full_path)
                        removed_artifact_backups.append(rel_path)
                    except Exception as remove_error:
                        logging.warning(
                            f"Snapshot restore could not remove orphaned backup {rel_path}: {remove_error}"
                        )
        except Exception as scan_error:
            logging.warning(f"Snapshot restore orphaned backup cleanup failed: {scan_error}")

        if removed_artifact_backups:
            logging.info(
                f"Snapshot restore removed {len(removed_artifact_backups)} orphaned backup(s)"
            )

        self._cleanup_empty_dirs()
