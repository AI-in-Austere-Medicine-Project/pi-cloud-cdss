"""The suite does not collect the scenario and flagged-test files here: they are written against the bench's
stand-ins (contract.turn(), served()) and fail by design. tools/v6_gate.py runs them on the whole pipeline; the
reader's hand cases and the check itself run in tests/test_v6_check_in_repo.py."""
collect_ignore = ["acceptance/test_acceptance.py", "flagged/test_flagged.py"]
