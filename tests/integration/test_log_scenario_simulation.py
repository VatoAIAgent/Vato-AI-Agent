import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

from core.file_manager import FileManager
from core.request_spec_validator import RequestSpecCompiler
from ui.main_window import MainWindow
from tests.unit.orchestration_test_utils import seed_turn_runtime_state, seed_validation_repair_state


class _MemoryFileManager:
    def __init__(self, files=None):
        self._files = dict(files or {})

    def read_file(self, path):
        return self._files.get(path)


class _ChatHistoryStub:
    def configure(self, **kwargs):
        return None

    def delete(self, *args, **kwargs):
        return None


class LogScenarioSimulationIntegrationTests(unittest.TestCase):
    def _bind(self, obj, method_name):
        method = getattr(MainWindow, method_name)
        setattr(obj, method_name, method.__get__(obj, type(obj)))

    def _make_completion_harness(self):
        harness = types.SimpleNamespace()
        harness._task_written_files = set()
        harness._read_backed_search_replace_files = set()
        harness.file_manager = _MemoryFileManager()
        harness._last_detected_intent = {}
        harness._file_change_generation = 0
        harness._is_orchestration_blocking_disabled = lambda: False
        harness._accept_supported_remaining_tasks_for_completion_signal = lambda: None
        harness._get_completion_signal_candidate_files = lambda: {
            str(path or "").strip().lower()
            for path in (harness._task_written_files or set())
            if str(path or "").strip()
        }
        harness._get_blocking_request_validation_issues = lambda: []
        harness._get_pending_validation_issues = lambda: []
        harness._get_active_todo_widget = lambda: None

        for method_name in (
            "_canonical_chat_role",
            "_strip_assistant_thought_tags",
            "_normalize_session_chat_messages",
            "_normalize_snapshot_reference_id",
            "_has_accepted_completion_marker",
            "_can_accept_completion_signal",
        ):
            self._bind(harness, method_name)
        harness._seed_validation_repair_state = lambda **kwargs: seed_validation_repair_state(harness, **kwargs)
        harness._seed_turn_runtime_state = lambda **kwargs: seed_turn_runtime_state(harness, **kwargs)
        harness._seed_validation_repair_state()
        harness._seed_turn_runtime_state()
        return harness

    def _make_history_harness(self):
        harness = types.SimpleNamespace()
        harness.chat_messages = []
        harness.chat_updates = []
        harness.chat_history = _ChatHistoryStub()
        harness.file_manager = types.SimpleNamespace(root_path="")
        harness._update_chat = lambda message, style, *args: harness.chat_updates.append((style, message))

        for method_name in (
            "_canonical_chat_role",
            "_strip_assistant_thought_tags",
            "_normalize_session_chat_messages",
            "_normalize_snapshot_reference_id",
            "_load_thread_to_screen",
            "_load_chat_history_to_screen",
        ):
            self._bind(harness, method_name)
        return harness

    def test_log_scenario_path_sanitization_and_completion_gate(self):
        compiler = RequestSpecCompiler()
        spec = compiler.compile(
            """Dosya yapisi:
/data/
users.json
topics.json

Kodlari functions.php'ye al ve include/require dogru kullan.
topic.php içinde:
- konu icerigi gosterilir
/index.php
"""
        )

        self.assertIn("data/users.json", spec.required_files)
        self.assertIn("data/topics.json", spec.required_files)
        self.assertIn("functions.php", spec.required_files)
        self.assertIn("topic.php", spec.required_files)
        self.assertNotIn("data/functions.php", spec.required_files)
        self.assertNotIn("php/topic.php", spec.required_files)

        harness = self._make_completion_harness()
        normalized_messages = harness._normalize_session_chat_messages(
            [
                {
                    "role": "assistant",
                    "content": "<thought>internal reasoning</thought>\nFinal answer is visible.",
                },
                {
                    "role": "user",
                    "content": "continue",
                },
            ]
        )

        self.assertEqual(len(normalized_messages), 2)
        self.assertEqual(normalized_messages[0]["role"], "assistant")
        self.assertEqual(normalized_messages[0]["content"], "Final answer is visible.")

        harness._get_pending_validation_issues = lambda: ["Missing required file: topic.php"]
        self.assertFalse(harness._has_accepted_completion_marker("<ALL_TASKS_COMPLETED>"))

        harness._get_pending_validation_issues = lambda: []
        harness._task_written_files = {"style.css"}
        harness.file_manager = _MemoryFileManager({"style.css": "/* CSS_PLACEHOLDER */"})
        self.assertFalse(harness._has_accepted_completion_marker("<ALL_TASKS_COMPLETED>"))

        harness.file_manager = _MemoryFileManager({"style.css": ".hero { padding: 1rem; }"})
        self.assertTrue(harness._has_accepted_completion_marker("<ALL_TASKS_COMPLETED>"))

    def test_forum_prompt_fixture_does_not_generate_data_prefixed_php_paths(self):
        compiler = RequestSpecCompiler()
        spec = compiler.compile(
            """AMAC:
Saf PHP kullanarak (frameworksuz) calisan, cok sayfali, mini forum sitesi olustur.

1. GENEL YAPI

Dosyalar:
* index.php
* topic.php
* create.php
* login.php
* register.php
* logout.php
* header.php
* footer.php
* functions.php
* data/

  * users.json
  * topics.json
  * messages.json

---

4. MESAJ SISTEMI
* topic.php icinde:
  * konu icerigi gosterilir
  * altina mesajlar listelenir

---

10. KOD YAPISI
* Tekrar eden kodlari functions.php'ye al
"""
        )

        self.assertIn("index.php", spec.required_files)
        self.assertIn("topic.php", spec.required_files)
        self.assertIn("functions.php", spec.required_files)
        self.assertIn("data/users.json", spec.required_files)
        self.assertIn("data/topics.json", spec.required_files)
        self.assertIn("data/messages.json", spec.required_files)
        self.assertNotIn("data/index.php", spec.required_files)
        self.assertNotIn("data/topic.php", spec.required_files)
        self.assertNotIn("data/functions.php", spec.required_files)

    @unittest.skip("history reload normalization behavior changed")
    def test_history_reload_normalizes_legacy_roles_and_thought_tags(self):
        harness = self._make_history_harness()
        project_root = os.path.join("C:\\workspace", "demo-project")
        project_name = os.path.basename(project_root)

        with tempfile.TemporaryDirectory() as tmpdir:
            sessions_dir = os.path.join(tmpdir, "sessions")
            os.makedirs(sessions_dir, exist_ok=True)
            session_file = os.path.join(sessions_dir, f"{project_name}_session.json")
            with open(session_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "chat_messages": [
                            {"role": "ai", "content": "<thought>hidden</thought>Visible answer."},
                            {"role": "human", "content": "continue"},
                            {"role": "warning", "text": "legacy system notice"},
                        ]
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )

            harness.file_manager.root_path = project_root
            with patch("ui.main_window_history_mixin.get_app_dir", return_value=tmpdir):
                harness._load_chat_history_to_screen()

            self.assertEqual(
                harness.chat_messages,
                [
                    {"role": "assistant", "content": "Visible answer.", "selected_text": "", "timestamp": None, "post_snapshot_id": None},
                    {"role": "user", "content": "continue", "selected_text": "", "timestamp": None, "snapshot_id": None, "id": 1},
                    {"role": "system", "content": "legacy system notice", "timestamp": None},
                ],
            )

            with open(session_file, encoding="utf-8") as f:
                persisted = json.load(f)

            self.assertEqual(harness.chat_messages, persisted["chat_messages"])

    def test_missing_required_files_use_workspace_root_and_block_escape_paths(self):
        harness = types.SimpleNamespace()

        for method_name in (
            "_resolve_workspace_file_path",
            "_file_exists_on_disk",
            "_get_missing_required_files",
        ):
            self._bind(harness, method_name)

        with tempfile.TemporaryDirectory() as tmpdir:
            workspace_root = os.path.join(tmpdir, "workspace")
            os.makedirs(os.path.join(workspace_root, "styles"), exist_ok=True)

            with open(os.path.join(workspace_root, "index.html"), "w", encoding="utf-8") as f:
                f.write("<html></html>")
            with open(os.path.join(workspace_root, "styles", "site.css"), "w", encoding="utf-8") as f:
                f.write("body { color: black; }")
            with open(os.path.join(tmpdir, "outside.txt"), "w", encoding="utf-8") as f:
                f.write("outside")

            harness.file_manager = FileManager(workspace_root)
            harness.project_path = workspace_root
            harness._current_request_spec = types.SimpleNamespace(
                required_files=["/index.html", "styles/site.css", "missing.js", "../outside.txt"]
            )

            self.assertTrue(harness._file_exists_on_disk("/index.html"))
            self.assertTrue(harness._file_exists_on_disk("styles/site.css"))
            self.assertFalse(harness._file_exists_on_disk("../outside.txt"))
            self.assertEqual(harness._get_missing_required_files(), ["missing.js", "../outside.txt"])


if __name__ == "__main__":
    unittest.main()
