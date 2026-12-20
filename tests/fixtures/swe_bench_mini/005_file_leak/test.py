"""Regression tests for ZeroDivisionError bug."""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from buggy import safe_divide


def test_normal_division():
    assert safe_divide(10, 2) == 5.0


def test_zero_denominator():
    assert safe_divide(10, 0) is None


def test_zero_numerator():
    assert safe_divide(0, 5) == 0.0


if __name__ == "__main__":
    test_normal_division()
    test_zero_denominator()
    test_zero_numerator()
    print("All tests passed.")
