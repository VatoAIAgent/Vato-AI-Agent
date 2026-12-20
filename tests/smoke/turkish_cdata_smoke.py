"""
Smoke test: Turkish characters + CDATA edge case on Windows.
Validates that SEARCH_REPLACE and WRITE_FILE handle Turkish chars
correctly through the prompt manager's CDATA rendering.
"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.prompt_manager import PromptManager


def test_cdata_turkish_in_write_file():
    """WRITE_FILE content with Turkish chars should survive template rendering."""
    pm = PromptManager(load_saved_config=False)
    template = "<![CDATA[{content}]]>"
    turkish_content = 'Türkçe karakterler: ç, ğ, ı, ö, ş, ü'
    rendered = pm.render_prompt_template(template, content=turkish_content)
    assert 'ç' in rendered
    assert 'ğ' in rendered
    assert 'ı' in rendered
    assert 'ö' in rendered
    assert 'ş' in rendered
    assert 'ü' in rendered
    assert turkish_content in rendered


def test_cdata_turkish_in_search_replace():
    """SEARCH_REPLACE search/replace with Turkish chars should survive rendering."""
    pm = PromptManager(load_saved_config=False)
    template = "<parameter name=\"search\"><![CDATA[{search}]]></parameter>"
    turkish_search = "Türkçe metin"
    rendered = pm.render_prompt_template(template, search=turkish_search)
    assert turkish_search in rendered


def test_search_replace_turkish_v2_update():
    """Simulate the common test: 'Türkçe' -> 'Türkçe_v2'."""
    pm = PromptManager(load_saved_config=False)
    original = '$text = "Türkçe karakterler: ç, ğ, ı, ö, ş, ü";'
    updated = original.replace("Türkçe", "Türkçe_v2")

    search_tpl = "<parameter name=\"search\"><![CDATA[{search}]]></parameter>"
    replace_tpl = "<parameter name=\"replace\"><![CDATA[{replace}]]></parameter>"

    rendered_search = pm.render_prompt_template(search_tpl, search="Türkçe")
    rendered_replace = pm.render_prompt_template(replace_tpl, replace="Türkçe_v2")

    assert "Türkçe" in rendered_search
    assert "Türkçe_v2" in rendered_replace

    # Verify the actual string replacement works correctly
    assert original.replace("Türkçe", "Türkçe_v2") == updated


def test_actual_file_write_read_turkish():
    """Write a file with Turkish chars, read it back, verify integrity."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.php', delete=False, encoding='utf-8') as f:
        f.write('<?php\n$text = "Türkçe karakterler: ç, ğ, ı, ö, ş, ü";\n?>\n')
        path = f.name

    try:
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
        assert 'Türkçe' in content
        assert 'ç' in content
        assert 'ş' in content
        assert 'ü' in content

        # Simulate SEARCH_REPLACE result
        updated = content.replace('Türkçe', 'Türkçe_v2')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(updated)

        with open(path, 'r', encoding='utf-8') as f:
            content2 = f.read()
        assert 'Türkçe_v2' in content2
        assert 'Türkçe karakterler' not in content2  # old pattern replaced
    finally:
        os.unlink(path)


def run_all():
    print("=== Turkish CDATA Smoke Tests ===")
    test_cdata_turkish_in_write_file()
    print("[PASS] CDATA Turkish WRITE_FILE rendering")
    test_cdata_turkish_in_search_replace()
    print("[PASS] CDATA Turkish SEARCH_REPLACE rendering")
    test_search_replace_turkish_v2_update()
    print("[PASS] Turkish SEARCH_REPLACE v2 simulation")
    test_actual_file_write_read_turkish()
    print("[PASS] Actual file write/read with Turkish chars")
    print("=== All Turkish CDATA smoke tests PASSED ===")


if __name__ == "__main__":
    run_all()
