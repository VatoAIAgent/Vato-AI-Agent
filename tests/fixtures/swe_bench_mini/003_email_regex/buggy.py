"""Email extraction utility — known regex bug."""

import re


def extract_email(text: str) -> str | None:
    """Return the first email found in text, or None.

    Bug: only matches .com TLDs and lowercase letters before @.
    """
    match = re.search(r"[a-z]+@[a-z]+\.com", text)
    return match.group(0) if match else None
