"""Throwaway: shows that a failing test fails the GitHub check. Never merge."""


def test_this_fails_on_purpose():
    assert False, "failing on purpose, to show the check goes red"
