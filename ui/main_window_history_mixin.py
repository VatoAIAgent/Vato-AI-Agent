from __future__ import annotations

import json
import os
import tkinter as tk

import customtkinter as ctk

from collections.abc import Sequence
from typing import Any, Literal, Protocol, TypedDict, Required, NotRequired
from collections.abc import Callable

from core.settings_manager import get_app_dir
from ui.themed_toplevel import ThemedToplevel


class _FileManagerProto(Protocol):
    root_path: str | None
    def read_file(self, file_path: str) -> str | None: ...
    def write_file(self, file_path: str, content: str) -> bool: ...
    def delete_file(self, file_path: str) -> bool: ...
    def set_root_path(self, new_path: str) -> bool: ...
    def list_files(self, path: str | None = None, recursive: bool = False) -> list[str]: ...
    def resolve_workspace_path(self, file_path: str) -> str | None: ...
    def get_full_path(self, relative_path: str) -> str | None: ...
    python_path: str


class _ChatEntryProto(Protocol):
    def delete(self, index1: str, index2: str) -> None: ...
    def get(self, index1: str, index2: str) -> str: ...
    def insert(self, index: str, text: str) -> None: ...
    def configure(self, require_redraw: bool = False, **kwargs: object) -> None: ...
    def cget(self, attribute_name: str) -> object: ...
    def grid(self, **kwargs: object) -> None: ...
    def bind(self, sequence: str | None = None, command: Callable[..., object] | None = None, add: str | bool = True) -> None: ...
    def edit_undo(self) -> None: ...
    def edit_redo(self) -> None: ...
    def event_generate(
        self,
        sequence: str,
        *,
        above: tk.Misc | int = ...,
        borderwidth: float | str = ...,
        button: int = ...,
        count: int = ...,
        data: Any = ...,
        delta: int = ...,
        detail: str = ...,
        focus: bool = ...,
        height: float | str = ...,
        keycode: int = ...,
        keysym: str = ...,
        mode: str = ...,
        override: bool = ...,
        place: Literal["PlaceOnTop", "PlaceOnBottom"] = ...,
        root: tk.Misc | int = ...,
        rootx: float | str = ...,
        rooty: float | str = ...,
        sendevent: bool = ...,
        serial: int = ...,
        state: int | str = ...,
        subwindow: tk.Misc | int = ...,
        time: int = ...,
        warp: bool = ...,
        width: float | str = ...,
        when: Literal["now", "tail", "head", "mark"] = ...,
        x: float | str = ...,
        y: float | str = ...,
    ) -> None: ...
    def tag_add(self, tagName: str, index1: str, index2: str) -> None: ...
    def edit_modified(self, flag: bool) -> None: ...
    def update_idletasks(self) -> None: ...
    def index(self, index: str) -> str: ...
    def focus_set(self) -> None: ...


class ChatMessage(TypedDict, total=False):
    role: Required[str]
    content: NotRequired[str]
    text: NotRequired[str]
    selected_text: NotRequired[str]
    timestamp: NotRequired[float | None]
    snapshot_id: NotRequired[str | None]
    post_snapshot_id: NotRequired[str | None]
    id: NotRequired[int]
    is_tool_output: NotRequired[bool]
    reasoning_content: NotRequired[str]


class ChatThread(TypedDict):
    messages: list[ChatMessage]
    start_idx: int
    end_idx: int


class _HistoryHost(Protocol):
    file_manager: Any
    chat_messages: Any
    chat_entry: Any
    _chat_normal_fg: str
    modern_chat: Any
    modern_chat_input: Any
    _restore_to_message: Any

    def _get_project_session_file_path(self, root_path: str | None = None, legacy: bool = False) -> str | None: ...
    def _canonical_chat_role(self, role: object) -> str: ...
    def _build_chat_batch_items_for_ui(self, messages: object) -> list[dict[str, object]]: ...
    def _strip_assistant_thought_tags(self, text: str) -> str: ...
    def _normalize_snapshot_reference_id(self, snapshot_id: object) -> str | None: ...
    def _is_new_chat_marker_message(self, msg: ChatMessage) -> bool: ...
    def _organize_chat_threads(self, chat_messages: list[ChatMessage]) -> list[ChatThread]: ...
    def _load_thread_to_screen(self, thread: object) -> None: ...
    def _delete_chat_thread(self, start_idx: object, end_idx: object, history_window: object = None) -> None: ...
    def _show_chat_history(self) -> None: ...
    def _restore_todo_state_from_chat_messages(self, messages: Any = None) -> None: ...
    def _normalize_session_chat_messages(self, raw_messages: object) -> list[ChatMessage]: ...
    def _clear_project_chat_state(self, clear_messages: bool = True) -> None: ...
    def _update_chat(self, text: object, role: object, msg_id: object = None) -> int | None: ...
    def _save_session(self) -> None: ...
    def winfo_children(self) -> Sequence[object]: ...


def resolve_project_session_file_for_history(host: _HistoryHost) -> str | None:
    root_path = getattr(getattr(host, "file_manager", None), "root_path", None)
    if not root_path:
        return None

    candidates: list[str] = []
    get_path = getattr(host, "_get_project_session_file_path", None)
    if callable(get_path):
        try:
            value = get_path()
            if isinstance(value, str) and value:
                candidates.append(value)
        except Exception:
            pass
        try:
            value = get_path(legacy=True)
            if isinstance(value, str) and value:
                candidates.append(value)
        except Exception:
            pass

    project_name = os.path.basename(os.path.normpath(root_path)) or "project"
    sessions_dir = os.path.join(get_app_dir(), "sessions")
    legacy_path = os.path.join(sessions_dir, f"{project_name}_session.json")
    if legacy_path not in candidates:
        candidates.append(legacy_path)

    existing = [path for path in candidates if path and os.path.exists(path)]
    if existing:
        try:
            return max(existing, key=lambda path: os.path.getmtime(path))
        except Exception:
            return existing[0]

    return candidates[0] if candidates else None


class MainWindowHistoryMixin:
    """Chat history normalization and thread helpers for MainWindow."""

    file_manager: Any
    chat_messages: list[ChatMessage]
    chat_entry: Any
    _chat_normal_fg: str

    def _normalize_session_chat_messages(self: _HistoryHost, raw_messages: object) -> list[ChatMessage]:
        normalized: list[ChatMessage] = []
        if not isinstance(raw_messages, list):
            return normalized

        def normalize_timestamp(value: object) -> float | None:
            if value is None or isinstance(value, bool):
                return None
            if isinstance(value, (int, float)):
                return float(value)
            if isinstance(value, str):
                stripped = value.strip()
                if not stripped:
                    return None
                try:
                    return float(stripped)
                except Exception:
                    return None
            return None

        for msg in raw_messages:
            if not isinstance(msg, dict):
                continue
            role = self._canonical_chat_role(msg.get('role'))
            if 'content' in msg and role in ('user', 'assistant', 'system', 'warning', 'error'):
                raw_content = msg.get('content', '')
                if not isinstance(raw_content, str):
                    continue
                content = raw_content
                if role == 'assistant':
                    content = self._strip_assistant_thought_tags(content)
                selected_text = ''
                if role == 'user':
                    raw_selected_text = msg.get('selected_text', '')
                    if isinstance(raw_selected_text, str):
                        selected_text = raw_selected_text
                msg_data: ChatMessage = {
                    'role': role,
                    'content': content,
                    'selected_text': selected_text,
                    'timestamp': normalize_timestamp(msg.get('timestamp', None))
                }
                if role == 'user':
                    msg_data['snapshot_id'] = self._normalize_snapshot_reference_id(msg.get('snapshot_id'))
                elif role == 'assistant':
                    msg_data['post_snapshot_id'] = self._normalize_snapshot_reference_id(msg.get('post_snapshot_id'))
                    reasoning = msg.get('reasoning_content')
                    if isinstance(reasoning, str) and reasoning:
                        msg_data['reasoning_content'] = reasoning
                normalized.append(msg_data)
                continue

            if 'text' in msg:
                raw_text = msg.get('text')
                text = raw_text.strip() if isinstance(raw_text, str) else ''
                if text and role in ('user', 'assistant', 'system', 'warning', 'error'):
                    entry: ChatMessage = {'role': role, 'content': text, 'timestamp': normalize_timestamp(msg.get('timestamp', None))}
                    if role == 'user':
                        entry['snapshot_id'] = self._normalize_snapshot_reference_id(msg.get('snapshot_id'))
                    elif role == 'assistant':
                        entry['post_snapshot_id'] = self._normalize_snapshot_reference_id(msg.get('post_snapshot_id'))
                    normalized.append(entry)
                elif text:
                    normalized.append({'role': 'system', 'content': text, 'timestamp': normalize_timestamp(msg.get('timestamp', None))})
                continue

        for idx, message in enumerate(normalized):
            message['id'] = idx

        return normalized

    def _normalize_snapshot_reference_id(self, snapshot_id: object) -> str | None:
        if isinstance(snapshot_id, str):
            normalized = snapshot_id.strip()
            if normalized:
                return normalized
        return None

    def _is_new_chat_marker_message(self, msg: ChatMessage) -> bool:
        """Return True for system marker entries that split chat threads."""
        if not isinstance(msg, dict):
            return False
        if msg.get('role') != 'system':
            return False
        text = str(msg.get('text', msg.get('content', '')) or '')
        return any(marker in text for marker in ("New chat started", "Yeni sohbet başlatıldı"))

    def _get_active_thread_messages(self: _HistoryHost, source_messages: list[ChatMessage] | None = None) -> list[ChatMessage]:
        """Return messages from the latest chat thread only (after last marker)."""
        messages = source_messages if isinstance(source_messages, list) else self.chat_messages

        start_idx = 0
        for index in range(len(messages) - 1, -1, -1):
            if self._is_new_chat_marker_message(messages[index]):
                start_idx = index + 1
                break
        return messages[start_idx:]

    def _organize_chat_threads(self: _HistoryHost, chat_messages: list[ChatMessage]) -> list[ChatThread]:
        """Chat mesajlarını konuşma thread'lerine göre organize eder."""
        threads: list[ChatThread] = []
        current_thread: list[ChatMessage] = []
        current_start_idx = 0

        def _is_meaningful_thread(items: list[ChatMessage]) -> bool:
            return any(
                isinstance(message, dict) and self._canonical_chat_role(message.get('role')) in ('user', 'assistant')
                for message in items
            )

        for idx, msg in enumerate(chat_messages):
            role = self._canonical_chat_role(msg.get('role', ''))
            message_text = msg.get('text', msg.get('content', ''))
            if not isinstance(message_text, str):
                message_text = ''

            if role == 'system' and any(
                marker in message_text
                for marker in ("New chat started", "Yeni sohbet başlatıldı")
            ):
                if current_thread and _is_meaningful_thread(current_thread):
                    threads.append({
                        'messages': current_thread,
                        'start_idx': current_start_idx,
                        'end_idx': idx
                    })
                    current_thread = []
                current_start_idx = idx

            current_thread.append(msg)

        if current_thread and _is_meaningful_thread(current_thread):
            threads.append({
                'messages': current_thread,
                'start_idx': current_start_idx,
                'end_idx': len(chat_messages)
            })

        return threads

    def _show_chat_history(self: _HistoryHost):
        """Chat geçmişini gösteren dialog açar."""
        history_window = ThemedToplevel(self, title="Chat History", width=700, height=500, accent_color="#3498db")
        history_window.bind("<Escape>", lambda e: history_window.destroy())

        main_frame = ctk.CTkFrame(history_window.content_frame, fg_color="#2c3e50")
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        scrollable_frame = ctk.CTkScrollableFrame(main_frame, height=350)
        scrollable_frame.pack(fill="both", expand=True)

        if self.file_manager.root_path:
            session_file = resolve_project_session_file_for_history(self)

            if session_file and os.path.exists(session_file):
                try:
                    with open(session_file, encoding='utf-8') as f:
                        session_data = json.load(f)

                    if not isinstance(session_data, dict):
                        session_data = {}

                    if session_data.get('chat_messages'):
                        normalized_messages = self._normalize_session_chat_messages(session_data.get('chat_messages'))

                        if normalized_messages != session_data.get('chat_messages'):
                            session_data['chat_messages'] = normalized_messages
                            try:
                                with open(session_file, 'w', encoding='utf-8') as f:
                                    json.dump(session_data, f, ensure_ascii=False, indent=4)
                            except Exception:
                                pass

                        threads = self._organize_chat_threads(normalized_messages)

                        if not threads:
                            no_history_label = ctk.CTkLabel(scrollable_frame, text="No saved chats found.", font=("Arial", 12))
                            no_history_label.pack(pady=20)
                        else:
                            for i, thread in enumerate(threads):
                                thread_messages = thread.get('messages', [])
                                thread_start_idx = thread.get('start_idx', 0)
                                thread_end_idx = thread.get('end_idx', 0)

                                user_msgs = [m for m in thread_messages if self._canonical_chat_role(m.get('role')) == 'user']
                                ai_msgs = [m for m in thread_messages if self._canonical_chat_role(m.get('role')) == 'assistant']
                                total_msgs = len(thread_messages)

                                first_timestamp = None
                                for msg in thread_messages:
                                    if msg.get('timestamp') is not None:
                                        first_timestamp = msg.get('timestamp')
                                        break

                                thread_frame = ctk.CTkFrame(scrollable_frame, fg_color="#34495e", corner_radius=8)
                                thread_frame.pack(fill="x", pady=5, padx=10)

                                if first_timestamp is not None:
                                    import datetime
                                    time_str = datetime.datetime.fromtimestamp(first_timestamp).strftime("%d.%m %H:%M")
                                    thread_title = f"💬 Chat #{i+1} ({time_str}) - {total_msgs} messages"
                                else:
                                    thread_title = f"💬 Chat #{i+1} - {total_msgs} messages"

                                title_label = ctk.CTkLabel(thread_frame, text=thread_title, font=("Arial", 12, "bold"), text_color="white")
                                title_label.pack(pady=8, padx=10)

                                details_text = f"   • {len(user_msgs)} user messages\n   • {len(ai_msgs)} AI replies"
                                details_label = ctk.CTkLabel(thread_frame, text=details_text, font=("Arial", 10), text_color="#ecf0f1")
                                details_label.pack(padx=10, pady=(0, 8))

                                actions_frame = ctk.CTkFrame(thread_frame, fg_color="transparent")
                                actions_frame.pack(pady=(0, 10))

                                load_btn = ctk.CTkButton(
                                    actions_frame,
                                    text="📂 Load this chat",
                                    width=180,
                                    height=30,
                                    font=("Arial", 10, "bold"),
                                    fg_color="#3498db",
                                    hover_color="#2980b9",
                                    command=lambda t=thread_messages: [self._load_thread_to_screen(t), history_window.destroy()]
                                )
                                load_btn.pack(side="left", padx=(0, 8))

                                delete_btn = ctk.CTkButton(
                                    actions_frame,
                                    text="🗑 Delete",
                                    width=120,
                                    height=30,
                                    font=("Arial", 10, "bold"),
                                    fg_color="#c0392b",
                                    hover_color="#962d22",
                                    command=lambda s=thread_start_idx, e=thread_end_idx, w=history_window: self._delete_chat_thread(s, e, w)
                                )
                                delete_btn.pack(side="left")
                    else:
                        no_history_label = ctk.CTkLabel(scrollable_frame, text="No saved chats found for this project.", font=("Arial", 12))
                        no_history_label.pack(pady=20)

                except Exception as e:
                    error_label = ctk.CTkLabel(scrollable_frame, text=f"Failed to read history: {e}", font=("Arial", 12), text_color="#e74c3c")
                    error_label.pack(pady=20)
            else:
                no_history_label = ctk.CTkLabel(scrollable_frame, text="No saved chats found for this project.", font=("Arial", 12))
                no_history_label.pack(pady=20)
        else:
            temp_messages = self.chat_messages if isinstance(self.chat_messages, list) else []
            threads = self._organize_chat_threads(temp_messages)

            if not threads:
                no_project_label = ctk.CTkLabel(scrollable_frame, text="Open a project first.", font=("Arial", 12))
                no_project_label.pack(pady=20)
            else:
                info_label = ctk.CTkLabel(
                    scrollable_frame,
                    text="Temporary history (current session, no project)",
                    font=("Arial", 11),
                    text_color="#bdc3c7"
                )
                info_label.pack(pady=(8, 12))

                for i, thread in enumerate(threads):
                    thread_messages = thread.get('messages', [])
                    user_msgs = [m for m in thread_messages if self._canonical_chat_role(m.get('role')) == 'user']
                    ai_msgs = [m for m in thread_messages if self._canonical_chat_role(m.get('role')) == 'assistant']
                    total_msgs = len(thread_messages)

                    thread_frame = ctk.CTkFrame(scrollable_frame, fg_color="#34495e", corner_radius=8)
                    thread_frame.pack(fill="x", pady=5, padx=10)

                    thread_title = f"💬 Chat #{i+1} - {total_msgs} messages"
                    title_label = ctk.CTkLabel(thread_frame, text=thread_title, font=("Arial", 12, "bold"), text_color="white")
                    title_label.pack(pady=8, padx=10)

                    details_text = f"   • {len(user_msgs)} user messages\n   • {len(ai_msgs)} AI replies"
                    details_label = ctk.CTkLabel(thread_frame, text=details_text, font=("Arial", 10), text_color="#ecf0f1")
                    details_label.pack(padx=10, pady=(0, 8))

                    load_btn = ctk.CTkButton(
                        thread_frame,
                        text="📂 Load this chat",
                        width=180,
                        height=30,
                        font=("Arial", 10, "bold"),
                        fg_color="#3498db",
                        hover_color="#2980b9",
                        command=lambda t=thread_messages: [self._load_thread_to_screen(t), history_window.destroy()]
                    )
                    load_btn.pack(pady=(0, 10))

        close_btn = ctk.CTkButton(main_frame, text="Close", width=100, height=30, font=("Arial", 12), fg_color="#e74c3c", command=history_window.destroy)
        close_btn.pack(pady=(10, 0))
        history_window.show_modal(self)

    def _load_thread_to_screen(self: _HistoryHost, thread: object) -> None:
        """Belirtilen konuşma thread'ini chat ekranına yükler."""
        try:
            normalized_thread = self._normalize_session_chat_messages(thread)
            if not normalized_thread:
                raise ValueError("Chat thread is empty or invalid.")

            self._clear_project_chat_state()

            # Batch rebuild: tüm mesajları bir kerede ekle
            if hasattr(self, 'modern_chat') and self.modern_chat:
                batch_items = self._build_chat_batch_items_for_ui(normalized_thread)
                self.modern_chat.add_messages_batch(batch_items)
            else:
                for msg in normalized_thread:
                    role = msg.get('role', 'unknown')
                    if role == 'user':
                        self._update_chat(f"You: {msg.get('content', '')}\n", "user")
                    elif role == 'assistant':
                        self._update_chat(f"AI: {msg.get('content', '')}\n", "ai")
                    elif role in ('system', 'warning', 'error'):
                        self._update_chat(msg.get('content', ''), role)

            self.chat_messages = normalized_thread
            if hasattr(self, '_restore_todo_state_from_chat_messages'):
                try:
                    self._restore_todo_state_from_chat_messages()
                except Exception:
                    pass

            self._update_chat("Chat loaded. You can continue.\n", "system")

        except Exception as e:
            self._update_chat(f"Failed to load chat: {e}\n", "error")

    def _load_chat_history_to_screen(self: _HistoryHost) -> None:
        """Session dosyasındaki tüm konuşmayı chat ekranına yükler."""
        try:
            if self.file_manager.root_path:
                session_file = resolve_project_session_file_for_history(self)

                if session_file and os.path.exists(session_file):
                    with open(session_file, encoding='utf-8') as f:
                        session_data = json.load(f)

                    if not isinstance(session_data, dict):
                        session_data = {}

                    if session_data.get('chat_messages'):
                        normalized_messages = self._normalize_session_chat_messages(session_data['chat_messages'])
                        if normalized_messages != session_data.get('chat_messages'):
                            session_data['chat_messages'] = normalized_messages
                            try:
                                with open(session_file, 'w', encoding='utf-8') as f:
                                    json.dump(session_data, f, ensure_ascii=False, indent=4)
                            except Exception:
                                pass

                        if not normalized_messages:
                            self._update_chat("No saved chat history found.\n", "system")
                            return

                        self._clear_project_chat_state()

                        # Batch rebuild
                        if hasattr(self, 'modern_chat') and self.modern_chat:
                            batch_items = self._build_chat_batch_items_for_ui(normalized_messages)
                            self.modern_chat.add_messages_batch(batch_items)
                        else:
                            for i, msg in enumerate(normalized_messages):
                                role = msg.get('role', 'unknown')
                                if role == 'user':
                                    self._update_chat(f"You: {msg.get('content', '')}\n", "user", i)
                                elif role == 'assistant':
                                    self._update_chat(f"AI: {msg.get('content', '')}\n", "ai")
                                elif role in ('system', 'warning', 'error'):
                                    self._update_chat(msg.get('content', ''), role)

                        self.chat_messages = normalized_messages
                        if hasattr(self, '_restore_todo_state_from_chat_messages'):
                            try:
                                self._restore_todo_state_from_chat_messages()
                            except Exception:
                                pass

                        self._update_chat("Chat history loaded.\n", "system")
                    else:
                        self._update_chat("No saved chat history found.\n", "system")
                else:
                    self._update_chat("Session file not found.\n", "system")
            else:
                self._update_chat("Open a project first.\n", "system")
        except Exception as e:
            self._update_chat(f"Failed to load chat history: {e}\n", "error")

    def _delete_chat_thread(self: _HistoryHost, start_idx: object, end_idx: object, history_window: object = None) -> None:
        """Belirli bir konuşma thread'ini session dosyasından kalıcı olarak siler."""
        from tkinter import messagebox

        if not messagebox.askyesno("Delete Chat", "Bu konuşma kalıcı olarak silinsin mi?"):
            return

        try:
            if not self.file_manager.root_path:
                messagebox.showwarning("Warning", "Open a project first.")
                return

            session_file = resolve_project_session_file_for_history(self)

            if not session_file or not os.path.exists(session_file):
                messagebox.showerror("Error", "Session file not found.")
                return

            with open(session_file, encoding='utf-8') as f:
                session_data = json.load(f)

            if not isinstance(session_data, dict):
                session_data = {}

            raw_messages = session_data.get('chat_messages', [])
            messages = self._normalize_session_chat_messages(raw_messages)
            try:
                safe_start = int(start_idx) if isinstance(start_idx, (int, str)) and not isinstance(start_idx, bool) else 0
            except Exception:
                safe_start = 0
            try:
                safe_end = int(end_idx) if isinstance(end_idx, (int, str)) and not isinstance(end_idx, bool) else len(messages)
            except Exception:
                safe_end = len(messages)
            safe_start = max(0, safe_start)
            safe_end = min(len(messages), safe_end)

            if safe_start >= safe_end:
                messagebox.showwarning("Warning", "Chat range is invalid.")
                return

            del messages[safe_start:safe_end]
            session_data['chat_messages'] = messages

            with open(session_file, 'w', encoding='utf-8') as f:
                json.dump(session_data, f, ensure_ascii=False, indent=4)

            self.chat_messages = self._normalize_session_chat_messages(messages)

            if history_window is not None:
                try:
                    destroy = getattr(history_window, "destroy", None)
                    if callable(destroy):
                        destroy()
                except Exception:
                    pass
                self._show_chat_history()

            self._update_chat("Chat thread deleted from history.\n", "system")
            # Refresh main chat UI to reflect deletion
            self._clear_project_chat_state()
            try:
                if hasattr(self, 'modern_chat') and self.modern_chat:
                    batch_items = self._build_chat_batch_items_for_ui(self.chat_messages)
                    self.modern_chat.add_messages_batch(batch_items)
            except Exception:
                pass
            self._save_session()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete chat thread: {e}")

    def _restore_chat_message(self: _HistoryHost, message_content: str) -> None:
        """Seçili chat mesajını input'a geri yükler."""
        # Modern input'u kontrol et
        if hasattr(self, 'modern_chat_input') and self.modern_chat_input:
            self.modern_chat_input.set_content(message_content)
            self.modern_chat_input.focus()
        else:
            self.chat_entry.delete("1.0", tk.END)
            self.chat_entry.insert("1.0", message_content)
            self.chat_entry.configure(text_color=self._chat_normal_fg)
            self.chat_entry.focus_set()

    def _delete_chat_message(self: _HistoryHost, message_index: int) -> None:
        """Belirtilen indeksteki chat mesajını siler."""
        from tkinter import messagebox

        try:
            if self.file_manager.root_path:
                session_file = resolve_project_session_file_for_history(self)

                if session_file and os.path.exists(session_file):
                    with open(session_file, encoding='utf-8') as f:
                        session_data = json.load(f)

                    if not isinstance(session_data, dict):
                        session_data = {}

                    messages = self._normalize_session_chat_messages(session_data.get('chat_messages', []))

                    if 0 <= message_index < len(messages):
                        deleted_message = messages[message_index]
                        role = deleted_message.get('role', 'unknown')
                        content_preview = deleted_message.get('content', '')[:50]

                        messages.pop(message_index)
                        session_data['chat_messages'] = messages

                        with open(session_file, 'w', encoding='utf-8') as f:
                            json.dump(session_data, f, ensure_ascii=False, indent=4)

                        self.chat_messages = messages

                        role_text = "User" if role == 'user' else "AI" if role == 'assistant' else "System"
                        self._update_chat(f"Deleted {role_text} message: {content_preview}...\n", "system")

                        # Refresh main chat UI to reflect deletion
                        self._clear_project_chat_state()
                        try:
                            if hasattr(self, 'modern_chat') and self.modern_chat:
                                batch_items = self._build_chat_batch_items_for_ui(self.chat_messages)
                                self.modern_chat.add_messages_batch(batch_items)
                        except Exception:
                            pass

                        existing_history_windows = [
                            widget
                            for widget in self.winfo_children()
                            if isinstance(widget, ctk.CTkToplevel) and widget.title() == "Chat History"
                        ]

                        self._show_chat_history()

                        for widget in existing_history_windows:
                            try:
                                widget.destroy()
                            except Exception:
                                pass
                    else:
                        messagebox.showerror("Error", "Message not found.")
                else:
                    messagebox.showerror("Error", "Session file not found.")
            else:
                messagebox.showwarning("Warning", "Open a project first.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete message: {e}")
