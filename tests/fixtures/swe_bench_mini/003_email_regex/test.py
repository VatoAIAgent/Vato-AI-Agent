"""Regression tests for email regex bug."""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from buggy import extract_email


def test_com_tld():
    assert extract_email("Contact user@domain.com") == "user@domain.com"


def test_net_tld():
    assert extract_email("Reach john@example.net please") == "john@example.net"


def test_org_tld():
    assert extract_email("Jane.Doe@company.org") == "Jane.Doe@company.org"


def test_numeric_local():
    assert extract_email("user123@domain.com") == "user123@domain.com"


def test_no_match():
    assert extract_email("No email here") is None


if __name__ == "__main__":
    test_com_tld()
    test_net_tld()
    test_org_tld()
    test_numeric_local()
    test_no_match()
    print("All tests passed.")
