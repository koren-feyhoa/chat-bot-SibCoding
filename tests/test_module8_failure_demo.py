"""Opt-in intentional CI failure; normal PR and push checks stay real."""

import os

import pytest


@pytest.mark.skipif(os.getenv("MODULE8_DEMO_FAIL") != "1", reason="Manual CI gate demonstration")
def test_module8_failure_demonstration():
    pytest.fail("Intentional failure: must block image publication and PR merge")
