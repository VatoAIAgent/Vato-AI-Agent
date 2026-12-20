"""Regression tests for config KeyError bug."""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from buggy import get_timeout


def test_present_key():
    assert get_timeout({"timeout": 30}) == 30


def test_missing_key():
    assert get_timeout({}) == 10


def test_other_keys_only():
    assert get_timeout({"retries": 3}) == 10


if __name__ == "__main__":
    test_present_key()
    test_missing_key()
    test_other_keys_only()
    print("All tests passed.")
