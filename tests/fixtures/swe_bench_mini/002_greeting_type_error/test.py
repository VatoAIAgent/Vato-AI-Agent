"""Regression tests for greeting type error."""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from buggy import greet


def test_string():
    assert greet("Alice") == "Hello Alice"


def test_int():
    assert greet(42) == "Hello 42"


def test_none():
    assert greet(None) == "Hello None"


if __name__ == "__main__":
    test_string()
    test_int()
    test_none()
    print("All tests passed.")
