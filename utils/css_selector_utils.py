import re
from typing import Any


def extract_inline_script_dynamic_selectors(content: str, validator: Any) -> tuple[set[str], set[str]]:
    dynamic_classes: set[str] = set()
    dynamic_ids: set[str] = set()
    extractor = getattr(validator, '_extract_js_dynamic_selectors', None)
    if not content:
        return dynamic_classes, dynamic_ids

    def _add_class_tokens(target: set[str], raw_value: str) -> None:
        for token in re.split(r"\s+", str(raw_value or "").strip()):
            if re.fullmatch(r"[A-Za-z_][\w-]*", token):
                target.add(token)

    def _add_id_token(target: set[str], raw_value: str) -> None:
        token = str(raw_value or "").strip()
        if re.fullmatch(r"[A-Za-z_][\w-]*", token):
            target.add(token)

    def _infer_template_expression_tokens(script_text: str, expression: str) -> set[str]:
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
                script_text,
            ):
                inferred.add(candidate)

        return inferred

    def _extract_script_fallback(script_text: str) -> tuple[set[str], set[str]]:
        script_classes: set[str] = set()
        script_ids: set[str] = set()

        def _add_template_attribute_tokens(raw_value: str, *, treat_as: str) -> None:
            value = str(raw_value or "")
            static_value = re.sub(r"\$\{.*?\}", " ", value)
            if treat_as == "class":
                _add_class_tokens(script_classes, static_value)
            else:
                _add_id_token(script_ids, static_value)

            for expression in re.findall(r"\$\{(.*?)\}", value, re.DOTALL):
                inferred_tokens = _infer_template_expression_tokens(script_text, expression)
                if treat_as == "class":
                    for token in inferred_tokens:
                        _add_class_tokens(script_classes, token)
                else:
                    for token in inferred_tokens:
                        _add_id_token(script_ids, token)

        for class_value in re.findall(r"class\s*=\s*[\"']([^\"']+)[\"']", script_text, re.IGNORECASE):
            _add_template_attribute_tokens(class_value, treat_as="class")
        for id_value in re.findall(r"id\s*=\s*[\"']([^\"']+)[\"']", script_text, re.IGNORECASE):
            _add_template_attribute_tokens(id_value, treat_as="id")

        for args in re.findall(r"\.classList\.(?:add|remove|toggle|replace)\((.*?)\)", script_text, re.DOTALL):
            for class_name in re.findall(r"[\"']([A-Za-z_][\w-]*)[\"']", args):
                script_classes.add(class_name)

        for class_value in re.findall(r"\.className\s*=\s*[\"'`]([^\"'`]+)[\"'`]", script_text):
            _add_template_attribute_tokens(class_value, treat_as="class")
        for id_value in re.findall(r"\.id\s*=\s*[\"'`]([A-Za-z_][\w-]*)[\"'`]", script_text):
            _add_id_token(script_ids, id_value)

        for attr_name, attr_value in re.findall(
            r"\.setAttribute\(\s*[\"'`](class|id)[\"'`]\s*,\s*[\"'`]([^\"'`]+)[\"'`]\s*\)",
            script_text,
            re.IGNORECASE,
        ):
            if attr_name.lower() == "class":
                _add_template_attribute_tokens(attr_value, treat_as="class")
            else:
                _add_template_attribute_tokens(attr_value, treat_as="id")

        return script_classes, script_ids

    for script_match in re.finditer(r'<script[^>]*>(.*?)</script>', content, re.DOTALL | re.IGNORECASE):
        script_text = script_match.group(1)
        if callable(extractor):
            extracted = extractor(script_text)
            if (
                isinstance(extracted, tuple)
                and len(extracted) == 2
                and isinstance(extracted[0], set)
                and isinstance(extracted[1], set)
            ):
                dynamic_classes.update(extracted[0])
                dynamic_ids.update(extracted[1])

        fallback_classes, fallback_ids = _extract_script_fallback(script_text)
        dynamic_classes.update(fallback_classes)
        dynamic_ids.update(fallback_ids)

    return dynamic_classes, dynamic_ids
