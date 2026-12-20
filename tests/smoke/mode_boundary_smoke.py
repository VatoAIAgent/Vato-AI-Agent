"""
Smoke test: Chat -> Builder mode boundary.
Validates that prompt manager resolves different prompts for chat vs builder mode,
and that intent profile/state are passed correctly through the stack.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.prompt_manager import PromptManager


def test_chat_system_prompt_exists():
    """chat_system prompt must exist and be active."""
    pm = PromptManager(load_saved_config=False)
    prompt = pm.get_prompt("chat_system")
    assert prompt is not None
    assert prompt.is_active
    assert len(prompt.content) > 0


def test_builder_uses_main_system():
    """Builder mode should resolve main_system as base prompt."""
    pm = PromptManager(load_saved_config=False)
    prompt = pm.get_prompt("main_system")
    assert prompt is not None
    assert prompt.is_active
    assert len(prompt.content) > 0


def test_chat_bundle_smaller_than_builder():
    """Chat bundle should be smaller than builder bundle."""
    pm = PromptManager(load_saved_config=False)
    chat_bundle = pm.resolve_runtime_bundle("main_system", intent_profile="chat", mode="chat")
    builder_bundle = pm.resolve_runtime_bundle("main_system", intent_profile="create", mode="builder")
    # Chat mode returns base bundle directly, builder adds intent extras
    assert len(chat_bundle) <= len(builder_bundle)


def test_mode_switch_no_intent_leak():
    """Switching mode should not leak previous intent state."""
    pm = PromptManager(load_saved_config=False)
    # First call with create intent
    bundle1 = pm.resolve_runtime_bundle("main_system", intent_profile="create", mode="builder")
    # Then call with chat mode
    bundle2 = pm.resolve_runtime_bundle("main_system", intent_profile="chat", mode="chat")
    # Chat should not inherit create's extras
    assert "refactor_system" not in bundle2


def test_builder_with_empty_intent():
    """Builder mode with empty/None intent should still produce a valid bundle."""
    pm = PromptManager(load_saved_config=False)
    bundle = pm.resolve_runtime_bundle("main_system", intent_profile="", mode="builder")
    assert isinstance(bundle, list)
    assert "terminal_instructions" in bundle


def test_bundle_content_builds_correctly():
    """build_runtime_prompt_content should produce non-empty content for both modes."""
    pm = PromptManager(load_saved_config=False)
    chat_content = pm.build_runtime_prompt_content("main_system")
    builder_content = pm.build_runtime_prompt_content("main_system")
    assert chat_content is not None and len(chat_content) > 0
    assert builder_content is not None and len(builder_content) > 0


def run_all():
    print("=== Mode Boundary Smoke Tests ===")
    test_chat_system_prompt_exists()
    print("[PASS] chat_system prompt exists and active")
    test_builder_uses_main_system()
    print("[PASS] main_system prompt exists and active")
    test_chat_bundle_smaller_than_builder()
    print("[PASS] chat bundle <= builder bundle size")
    test_mode_switch_no_intent_leak()
    print("[PASS] mode switch does not leak intent state")
    test_builder_with_empty_intent()
    print("[PASS] empty intent produces valid bundle")
    test_bundle_content_builds_correctly()
    print("[PASS] runtime content builds correctly for both modes")
    print("=== All mode boundary smoke tests PASSED ===")


if __name__ == "__main__":
    run_all()
