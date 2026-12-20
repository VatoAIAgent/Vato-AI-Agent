"""Regression tests for pagination bug."""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from buggy import calculate_total_pages


def test_exact_multiple():
    assert calculate_total_pages(9, 3) == 3


def test_non_exact_multiple():
    assert calculate_total_pages(10, 3) == 4


def test_single_page():
    assert calculate_total_pages(5, 10) == 1


def test_zero_items():
    assert calculate_total_pages(0, 10) == 0


if __name__ == "__main__":
    test_exact_multiple()
    test_non_exact_multiple()
    test_single_page()
    test_zero_items()
    print("All tests passed.")
