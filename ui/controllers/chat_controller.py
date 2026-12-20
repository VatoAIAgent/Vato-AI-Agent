"""
Chat Controller - AI interaction logic separated from UI
"""

import logging
import time
import threading
import re
from typing import Dict, List, Any, Optional
from core.ai_engine import AIEngine
from core.response_parser import ResponseParser
from core.realtime_streaming_parser import RealTimeStreamingParser
from core.task_tracker import get_task_tracker
from core.progress_reporter import get_ai_tracker, ProgressStage
from core.smart_batch_processor import get_parallel_tool_batch_processor
from core.interactive_options import get_interactive_manager, ask_single_choice, ask_confirm


class ChatController:
    """Handles AI chat interactions - separated from UI logic"""
    
    def __init__(self, ai_engine: AIEngine, file_manager, update_callback, main_window=None):
        self.ai_engine = ai_engine
        self.file_manager = file_manager
        self.update_callback = update_callback  # UI update callback
        self.main_window = main_window  # Reference to main window for UI operations
        self.realtime_parser = RealTimeStreamingParser()
        self.response_parser = ResponseParser()
        self.file_operation_count = 0  # File operation counter
        self.max_file_operations = 10  # Maximum file operations
        self.batch_processor = get_parallel_tool_batch_processor()
        self._sync_workspace_root_for_tools()
        self.progress_tracker = get_ai_tracker()
        self.interactive_manager = get_interactive_manager()
        self.current_operation_id = None

    def _sync_workspace_root_for_tools(self) -> None:
        root_path = getattr(self.file_manager, "root_path", None)
        if isinstance(root_path, str) and root_path:
            self.batch_processor = get_parallel_tool_batch_processor(root_path=root_path)
        
    def send_message(self, prompt: str, context: Dict[str, Any]) -> None:
        """Send message to AI with context"""
        try:
            self._sync_workspace_root_for_tools()
            # Start progress tracking
            self.current_operation_id = f"chat_{int(time.time() * 1000)}"
            reporter = self.progress_tracker.start_operation(
                self.current_operation_id,
                message="Initializing AI chat..."
            )
            
            # Progress callback - tek satırda güncelle, yeni satır ekleme
            last_progress_msg = [""]
            def progress_callback(state):
                if state.percent > 0 and state.percent < 100:
                    # Aynı mesajı tekrar gönderme
                    new_msg = f"⏳ {state.message} ({state.percent:.0f}%)"
                    if new_msg != last_progress_msg[0]:
                        last_progress_msg[0] = new_msg
                        self.update_callback(new_msg, "progress")
            
            reporter.callback = progress_callback
            reporter.start_stage(ProgressStage.ANALYZING, "Building context...")
            
            # Build context
            messages_with_context = self._build_context(prompt, context)
            reporter.update_progress(ProgressStage.PLANNING, 50, "Sending to AI...")
            
            # Start AI chat in thread
            def chat_task():
                try:
                    reporter.start_stage(ProgressStage.EXECUTING, "AI processing...")
                    stream = self.ai_engine.chat(messages_with_context, stream=True)
                    self._process_stream(stream, prompt, reporter)
                except Exception as e:
                    logging.error(f"Chat task error: {e}")
                    reporter.complete(False, f"Error: {e}")
                    self.update_callback(f"\n[Error]: {e}\n", "error")
            
            threading.Thread(target=chat_task, daemon=True).start()
            
        except Exception as e:
            logging.error(f"Send message error: {e}")
            self.update_callback(f"\n[Error]: {e}\n", "error")
    
    def _build_context(self, prompt: str, context: Dict[str, Any]) -> List[Dict]:
        """Build message context from current state"""
        messages_with_context = []
        
        # Add file context if available
        if context.get('editor_content') and not context.get('is_continuation'):
            current_file = context.get('current_file', 'Unknown')
            editor_content = context['editor_content']
            
            # Limit to first 50 lines for token management
            lines = editor_content.splitlines()
            if len(lines) > 50:
                lines = lines[:50]
                numbered_content = "\n".join([f"{i+1}: {line}" for i, line in enumerate(lines)])
                numbered_content += f"\n... (and {len(editor_content.splitlines()) - 50} more lines)"
            else:
                numbered_content = "\n".join([f"{i+1}: {line}" for i, line in enumerate(lines)])

            context_msg = f"\n\n[Current Open File: {current_file}]:\n```\n{numbered_content}\n```\n"
            messages_with_context = [{'role': 'user', 'content': prompt + context_msg}]
        else:
            messages_with_context = [{'role': 'user', 'content': prompt}]
        
        return messages_with_context
    
    def _process_stream(self, stream, _: str, reporter=None) -> None:
        """Process AI response stream"""
        full_response = ""
        chunk_count = 0
        buffer = ""
        last_ui_update = time.time()
        
        try:
            for chunk in stream:
                if self.ai_engine.stop_event.is_set():
                    if reporter:
                        reporter.cancel()
                    break
                
                chunk_count += 1
                
                # Update progress every 50 chunks
                if reporter and chunk_count % 50 == 0:
                    progress = min(95, chunk_count / 10)  # Approximate progress
                    reporter.update_progress(ProgressStage.EXECUTING, progress, f"Receiving response... ({chunk_count} chunks)")
                
                # Process chunk content
                if 'message' in chunk and 'content' in chunk['message']:
                    content = chunk['message']['content']
                    if content:
                        full_response += content
                        buffer += content
                        
                        if (time.time() - last_ui_update > 0.016) or (len(buffer) >= 80):
                            self.update_callback(buffer, "stream")
                            buffer = ""
                            last_ui_update = time.time()
                
                # Handle done signal
                if 'done' in chunk and chunk['done']:
                    break
            
            # Final update
            if buffer:
                self.update_callback(buffer, "final")
            
            # Complete progress tracking
            if reporter:
                reporter.start_stage(ProgressStage.VERIFYING, "Processing response...")
            
            # Process complete response for atomic operations
            if full_response:
                self._execute_atomic_operations(full_response)
                if reporter:
                    reporter.complete(True, "Response processed successfully")
            elif reporter:
                reporter.complete(True, "No operations to execute")
                
        except Exception as e:
            logging.error(f"Stream processing error: {e}")
            if reporter:
                reporter.complete(False, f"Stream error: {e}")
            self.update_callback(f"\n[Stream Error]: {e}\n", "error")
    
    def _execute_atomic_operations(self, full_response: str) -> None:
        """Execute file operations only after complete response"""
        try:
            # Parse WRITE_FILE operations
            write_pattern = r'WRITE_FILE:\s*([^\n\s]+)\s*\n(?:---)?\n?(.*?)(?:\n---|\n(?=WRITE_FILE:|SEARCH_REPLACE:|READ_FILE:|TODO_LIST:)|$)'
            write_matches = list(re.finditer(write_pattern, full_response, re.DOTALL))
            
            # File operation limit check - would exceed limit?
            if len(write_matches) + self.file_operation_count > self.max_file_operations:
                logging.warning(f"[SECURITY] Max file operations ({self.max_file_operations}) would be exceeded. Stopping AI.")
                self.ai_engine.stop_event.set()
                self.update_callback(f"\n[⚠️ Stopping: Maximum file operations ({self.max_file_operations}) reached]\n", "warning")
                return
            
            for match in write_matches:
                filename = re.sub(r'[\*\`]', '', match.group(1).strip())
                content = match.group(2).strip()
                
                if content and len(content) > 10:
                    resolve_path = getattr(self.file_manager, "resolve_workspace_path", None)
                    full_path = resolve_path(filename) if callable(resolve_path) else self.file_manager.get_full_path(filename)
                    if not full_path:
                        logging.warning(f"[SECURITY] Path traversal blocked: {filename}")
                        self.update_callback(f"\n[\u26a0\ufe0f BLOCKED] Path traversal attempt: {filename}\n", "warning")
                        continue
                    if self.file_manager.write_file(full_path, content):
                        self.file_operation_count += 1  # Increment counter
                        self.update_callback(f"\n[✅ Atomic: {filename} created]\n", "system")
                        
                        # Check task completion after each file operation
                        self._check_completion_after_operation()
            
            # Parse SEARCH_REPLACE operations  
            search_pattern = r'SEARCH_REPLACE\s*\n?\s*([^\n]+)\s*\n\s*SEARCH\s*\n(.*?)\s*\n\s*REPLACE\s*\n(.*?)(?=\n\n|\n[A-Z_]+:|$)'
            search_matches = list(re.finditer(search_pattern, full_response, re.DOTALL))
            
            # SEARCH_REPLACE limit check
            if len(search_matches) + self.file_operation_count > self.max_file_operations:
                logging.warning(f"[SECURITY] Max file operations ({self.max_file_operations}) would be exceeded. Stopping AI.")
                self.ai_engine.stop_event.set()
                self.update_callback(f"\n[⚠️ Stopping: Maximum file operations ({self.max_file_operations}) reached]\n", "warning")
                return
            
            for match in search_matches:
                filename = match.group(1).strip()
                search_text = match.group(2).strip()
                replace_text = match.group(3).strip()
                
                resolve_path = getattr(self.file_manager, "resolve_workspace_path", None)
                full_path = resolve_path(filename) if callable(resolve_path) else self.file_manager.get_full_path(filename)
                if not full_path:
                    logging.warning(f"[SECURITY] Path traversal blocked in SEARCH_REPLACE: {filename}")
                    self.update_callback(f"\n[\u26a0\ufe0f BLOCKED] Path traversal in SEARCH_REPLACE: {filename}\n", "warning")
                    continue
                file_content = self.file_manager.read_file(full_path)
                
                if file_content and search_text in file_content:
                    new_content = file_content.replace(search_text, replace_text)
                    if self.file_manager.write_file(full_path, new_content):
                        self.file_operation_count += 1  # Increment counter
                        self.update_callback(f"\n[✅ Atomic: {filename} updated]\n", "system")
                        
                        # Check task completion after each update
                        self._check_completion_after_operation()
            
            # Parse TODO_LIST operations
            todo_pattern = r'<TODO_LIST>(.*?)</TODO_LIST>'
            todo_matches = list(re.finditer(todo_pattern, full_response, re.DOTALL))
            
            for match in todo_matches:
                todo_content = match.group(1).strip()
                self._process_todo_list(todo_content)
            
            # 🆕 Parse interactive calls (ask_user_option)
            self._parse_and_execute_interactive_calls(full_response)
                        
        except Exception as e:
            logging.error(f"Atomic operations error: {e}")
    
    def _process_todo_list(self, todo_content: str) -> None:
        """Process todo list content from AI response"""
        try:
            # Extract title and tasks from todo content
            lines = todo_content.strip().split('\n')
            tasks = []
            title = "AI Generated Tasks"
            
            # Parse numbered tasks (1., 2., etc.)
            for line in lines:
                line = line.strip()
                if line:
                    # Remove numbering and bullet points
                    task = re.sub(r'^\d+\.\s*', '', line)
                    task = re.sub(r'^[-*]\s*', '', task)
                    task = re.sub(r'^<li>\s*|</li>\s*$', '', task)
                    
                    if task and len(task) > 2:  # Skip empty or very short lines
                        tasks.append(task)
            
            if tasks:
                # Call update callback with todo list data
                # The format should be compatible with main_window.py's update_todo_list_from_ai method
                self.update_callback({
                    'type': 'todo_list',
                    'title': title,
                    'tasks': tasks
                }, "todo_list")
                
                logging.info(f"Todo list processed: {title} with {len(tasks)} tasks")
                
        except Exception as e:
            logging.error(f"Todo list processing error: {e}")
    
    def _check_completion_after_operation(self):
        """🆕 Her dosya işleminden sonra - görev tamamlama kontrolü"""
        try:
            task_tracker = get_task_tracker()
            
            # Eğer aktif görevler varsa ve tüm dosyalar yazıldıysa
            if task_tracker.has_active_tasks():
                status = task_tracker.get_task_status()
                remaining = status['remaining_tasks']
                
                # Eğer kalan görev yoksa veya çok az kaldıysa
                if remaining == 0:
                    logging.info("🎉 TaskTracker: All tasks completed after file operation")
                    self.ai_engine.stop_event.set()
                    self.update_callback("\n🛑 All tasks completed. Stopping AI generation.\n", "system")
                elif remaining <= 2 and self.file_operation_count >= status['total_tasks']:
                    # Az sayıda görev kaldı ve dosya işlemleri tamamlandıysa
                    logging.info(f"⚠️ Only {remaining} tasks remaining - considering completion")
                    
            # Dosya işlem limiti kontrolü
            if self.file_operation_count >= self.max_file_operations:
                logging.warning(f"🛑 File operation limit ({self.max_file_operations}) reached - stopping AI")
                self.ai_engine.stop_event.set()
                self.update_callback(f"\n🛑 Maximum file operations ({self.max_file_operations}) reached. Stopping AI.\n", "warning")
                
        except Exception as e:
            logging.error(f"Completion check error: {e}")
    
    def stop_generation(self) -> None:
        """Stop AI generation"""
        self.ai_engine.stop_event.set()
    
    def continue_generation(self, last_response_tail: str) -> None:
        """Continue AI generation from where it stopped"""
        # 🆕 prompt_manager'dan continuation promptunu al
        try:
            continuation_prompt = self.ai_engine.prompt_manager.get_prompt("continuation")
            if continuation_prompt and continuation_prompt.is_active:
                prompt = continuation_prompt.content
            else:
                prompt = "Continue from where you left off. Review the previous conversation and complete the missing code."
        except Exception:
            prompt = "Continue from where you left off. Review the previous conversation and complete the missing code."
        
        context = {
            'is_continuation': True,
            'last_response_tail': last_response_tail
        }
        
        self.send_message(prompt, context)
    
    def ask_user_option(self, question: str, options: List[Dict[str, str]], timeout: int = 300) -> Optional[str]:
        """
        Kullanıcıya seçenekler sunar ve yanıt bekler
        
        Args:
            question: Soru metni
            options: [{'id': '1', 'label': 'Seçenek', 'description': 'Açıklama', 'emoji': '✅'}]
            timeout: Bekleme süresi (saniye)
        
        Returns:
            Seçilen option ID veya timeout ise None
        """
        # [SECURITY] Setting kontrolü - interaktif seçenekler kapalı mı?
        try:
            from core.settings_manager import get_settings
            settings = get_settings()
            if not getattr(settings, 'interactive_options_enabled', True):
                logging.info("[SECURITY] Interactive options disabled in settings, skipping question")
                return None
        except Exception as e:
            logging.warning(f"[SECURITY] Could not check interactive_options setting: {e}")
        
        try:
            result = ask_single_choice(question, options, timeout)
            return result
        except Exception as e:
            logging.error(f"[SECURITY] Interactive question error: {e}")
            return None
    
    def ask_user_confirm(self, question: str, timeout: int = 300) -> Optional[bool]:
        """
        Kullanıcıdan evet/hayır onayı alır
        
        Args:
            question: Soru metni
            timeout: Bekleme süresi (saniye)
        
        Returns:
            True (evet), False (hayır), veya timeout ise None
        """
        try:
            result = ask_confirm(question, timeout)
            return result
        except Exception as e:
            logging.error(f"[SECURITY] Confirm question error: {e}")
            return None
    
    def set_ui_callback_for_interactive(self, ui_callback):
        """Interactive options için UI callback ayarla"""
        self.interactive_manager.set_ui_callback(ui_callback)
    
    def _auto_encode_to_base64(self, response: str) -> str:
        """
        AI yanıtlarındaki XML parametrelerini otomatik olarak base64'e çevirir.
        Bu, ]]> gibi karakterlerin XML yapısını bozmasını önler.
        """
        import base64
        import re
        
        # <parameter name="...">...</parameter> pattern'lerini bul
        param_pattern = r'<parameter\s+name=["\']([^"\']+)["\']>(.*?)</parameter>'
        
        def encode_param(match):
            param_name = match.group(1)
            param_value = match.group(2)
            
            # Eğer içerik çok uzunsa veya ]]> içeriyorsa base64'e çevir
            if len(param_value) > 100 or ']]>' in param_value or '<' in param_value or '>' in param_value:
                try:
                    encoded = base64.b64encode(param_value.encode('utf-8')).decode('utf-8')
                    return f'<parameter name="{param_name}">[BASE64:{encoded}]</parameter>'
                except Exception:
                    # Encode hatası olursa orijinali döndür
                    return match.group(0)
            
            return match.group(0)
        
        # Tüm parametreleri işle
        return re.sub(param_pattern, encode_param, response, flags=re.DOTALL)

    def _parse_and_execute_interactive_calls(self, response: str) -> None:
        """XML formatındaki interactive call'ları parse eder ve çalıştırır - Base64 otomatik"""
        import json
        import base64
        import re
        
        # 🆕 AI yanıtını otomatik base64'e çevir
        response = self._auto_encode_to_base64(response)
        
        # ask_user_option call'larını bul
        pattern = r'<call\s+name=["\']ask_user_option["\']>(.*?)</call>'
        matches = re.findall(pattern, response, re.DOTALL | re.IGNORECASE)
        
        for match in matches:
            # Parametreleri çıkar - base64 decode desteği ile
            question_match = re.search(r'<parameter\s+name=["\']question["\']>(.*?)</parameter>', match, re.DOTALL)
            options_match = re.search(r'<parameter\s+name=["\']options["\']>(.*?)</parameter>', match, re.DOTALL)
            
            if question_match and options_match:
                question_raw = question_match.group(1).strip()
                options_raw = options_match.group(1).strip()
                
                # 🆕 Base64 decode
                if question_raw.startswith('[BASE64:') and question_raw.endswith(']'):
                    try:
                        question = base64.b64decode(question_raw[8:-1]).decode('utf-8')
                    except Exception:
                        question = question_raw
                else:
                    question = question_raw
                
                if options_raw.startswith('[BASE64:') and options_raw.endswith(']'):
                    try:
                        options_str = base64.b64decode(options_raw[8:-1]).decode('utf-8')
                    except Exception:
                        options_str = options_raw
                else:
                    options_str = options_raw
                
                try:
                    # JSON options'ı parse et
                    options = json.loads(options_str)
                    
                    # Kullanıcıya soru sor
                    logging.info(f"[INTERACTIVE] Asking user: {question}")
                    result = self.ask_user_option(question, options, timeout=300)
                    
                    if result:
                        self.update_callback(f"\n✅ Kullanıcı seçimi: {result}\n", "system")
                    else:
                        self.update_callback("\n⏰ Kullanıcı yanıt vermedi (timeout)\n", "warning")
                        
                except Exception as e:
                    logging.error(f"[INTERACTIVE] Error parsing options: {e}")
                    self.update_callback(f"\n❌ Error parsing options: {e}\n", "error")
    
    # ============================================================================
    # CHAT UI OPERATIONS (Phase 4)
    # ============================================================================

    def _clear_chat_auxiliary_surfaces(self, *, log_todo_errors: bool = False):
        """Clear todo and output surfaces associated with the visible chat."""
        if not self.main_window:
            return

        if hasattr(self.main_window, 'clear_todo_list'):
            try:
                self.main_window.clear_todo_list()
            except Exception as e:
                if log_todo_errors:
                    logging.debug(f"Error clearing todo list: {e}")

        terminal_controller = getattr(self.main_window, 'terminal_controller', None)
        if terminal_controller:
            try:
                terminal_controller.clear_output()
            except Exception:
                pass

        if hasattr(self.main_window, 'panel_manager') and self.main_window.panel_manager:
            try:
                self.main_window.panel_manager.clear_output()
            except Exception:
                pass
    
    def clear_chat(self):
        """Clear chat history and UI"""
        if self.main_window:
            self.main_window._clear_project_chat_state()
            self.main_window.current_chat_index = None
            
            # Clear AI engine caches (prevents stale context leaking)
            if hasattr(self.main_window, 'ai_engine') and self.main_window.ai_engine:
                try:
                    self.main_window.ai_engine.clear_file_caches()
                except Exception:
                    pass

            self._clear_chat_auxiliary_surfaces(log_todo_errors=True)
    
    def stop_chat(self):
        """Stop AI generation"""
        self.stop_generation()
        stop_chat_btn = getattr(self.main_window, 'stop_chat_btn', None) if self.main_window else None
        if stop_chat_btn is not None:
            try:
                stop_chat_btn.place_forget()
            except Exception:
                try:
                    stop_chat_btn.pack_forget()
                except Exception:
                    pass
        self.update_callback("\n[Generation stopped by user.]\n", "system")
    
    def start_new_chat(self):
        """Start new chat session"""
        # Save current session
        if self.main_window and hasattr(self.main_window, '_save_session'):
            if self.main_window.file_manager.root_path:
                try:
                    self.main_window._save_session()
                except Exception as e:
                    logging.debug(f"Error saving session: {e}")
        
        # Preserve past chats and start a new thread with a system marker
        if self.main_window:
            # Reset terminal runtime buffers and loop-detection state for fresh chat context
            if hasattr(self.main_window, '_reset_terminal_runtime_state'):
                try:
                    self.main_window._reset_terminal_runtime_state()
                except Exception:
                    pass

            # Clear AI engine caches and session memory so stale context does not leak
            # into the next chat (read_files_cache, failed_reads_cache, session_memory).
            if self.ai_engine:
                try:
                    self.ai_engine.clear_file_caches()
                except Exception:
                    pass
                try:
                    self.ai_engine.session_memory.clear()
                except Exception:
                    pass
                try:
                    self.ai_engine._session_memory_last_index = 0
                except Exception:
                    pass

            self.main_window._clear_project_chat_state(clear_messages=False)
            if not hasattr(self.main_window, 'chat_messages') or self.main_window.chat_messages is None:
                self.main_window.chat_messages = []

            self._clear_chat_auxiliary_surfaces()
        
            # Show system message
            self.update_callback("New chat started.\n", "system")
        
            # Add context marker message
            self.main_window.chat_messages.append({
                'role': 'system',
                'content': "New chat started.",
                'timestamp': time.time()
            })

            # Persist marker so history can show multiple chats even before next user message
            if hasattr(self.main_window, '_save_session'):
                try:
                    self.main_window._save_session()
                except Exception as e:
                    logging.debug(f"Error saving session after new chat marker: {e}")
        
            # Focus chat input
            if hasattr(self.main_window, 'modern_chat_input') and self.main_window.modern_chat_input:
                try:
                    self.main_window.modern_chat_input.focus()
                except Exception:
                    pass
            elif hasattr(self.main_window, 'chat_entry'):
                try:
                    self.main_window.chat_entry.focus_set()
                except Exception:
                    pass
    
    def add_output_message(self, text: str, tag: str = "output"):
        """Add output message to chat and panel"""
        if not self.main_window:
            return
            
        # Add to terminal panel if available
        terminal_controller = getattr(self.main_window, 'terminal_controller', None)
        if terminal_controller:
            try:
                terminal_controller.append_output(text + "\n", tag)
            except Exception:
                pass
        # Add to panel manager if available
        if hasattr(self.main_window, 'panel_manager') and self.main_window.panel_manager:
            try:
                self.main_window.panel_manager.add_output(text)
            except Exception:
                pass
        
        # Chat'e ekle - terminal output'ları için buffer kullan
        # Her satır için ayrı balon oluşmasını önlemek için
        if hasattr(self.main_window, '_buffer_terminal_output_for_chat'):
            try:
                self.main_window._buffer_terminal_output_for_chat(text, tag)
            except Exception:
                pass
        elif hasattr(self.main_window, '_update_chat'):
            # Fallback - direkt ekle (eski davranış)
            self.main_window._update_chat(text, "system")
    
    def add_problem_message(self, text: str, severity: str = "ERROR"):
        """Add problem/error message to chat and panel"""
        if self.main_window:
            # Add to terminal panel if available
            terminal_controller = getattr(self.main_window, 'terminal_controller', None)
            if terminal_controller:
                try:
                    terminal_controller.append_problem_output(text, severity)
                except Exception:
                    pass
            # Add to panel manager if available
            if hasattr(self.main_window, 'panel_manager') and self.main_window.panel_manager:
                try:
                    self.main_window.panel_manager.add_problem(severity, text)
                except Exception:
                    pass
            # Also update chat
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[{severity}]: {text}", "error" if severity == "ERROR" else "warning")
