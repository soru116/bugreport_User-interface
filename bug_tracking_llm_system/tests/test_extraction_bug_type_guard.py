"""bug_type guard: a model-produced non_bug is re-checked against ToJson's own non_bug definition."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from integration.extraction import guard_bug_type  # noqa: E402


class BugTypeGuardTests(unittest.TestCase):
    def test_traceback_turns_non_bug_into_crash(self) -> None:
        structured = {"bug_type": "non_bug", "error_message": "TypeError: unsupported operand type(s) for |: 'int' and 'NoneType'"}
        raw = {"title": "mask propagation fails", "description": "multiply raises an error"}
        correction = guard_bug_type(structured, raw)
        self.assertEqual(structured["bug_type"], "crash")
        self.assertEqual(correction["model_value"], "non_bug")
        self.assertIn("TypeError", correction["evidence"])

    def test_bug_words_without_exception_become_unknown(self) -> None:
        structured = {"bug_type": "non_bug", "error_message": ""}
        correction = guard_bug_type(structured, {"title": "Possible bug in io.fits related to D exponents", "description": "replace is not in place"})
        self.assertEqual(structured["bug_type"], "unknown")
        self.assertEqual(correction["value"], "unknown")

    def test_feature_request_stays_non_bug(self) -> None:
        structured = {"bug_type": "non_bug", "error_message": ""}
        raw = {"title": "No way to set the dialog message", "description": "There should be a setMessage(String) so the dialog fails less often"}
        self.assertIsNone(guard_bug_type(structured, raw))
        self.assertEqual(structured["bug_type"], "non_bug")

    def test_wip_stays_non_bug(self) -> None:
        structured = {"bug_type": "non_bug", "error_message": ""}
        self.assertIsNone(guard_bug_type(structured, {"title": "[WIP] tracing tests", "description": "tests fail for now"}))

    def test_reporter_value_and_other_types_are_left_alone(self) -> None:
        structured = {"bug_type": "non_bug", "error_message": "ValueError: x"}
        self.assertIsNone(guard_bug_type(structured, {"title": "t", "description": "d", "bug_type": "non_bug"}))
        other = {"bug_type": "logic_error", "error_message": "ValueError: x"}
        self.assertIsNone(guard_bug_type(other, {"title": "t", "description": "fails"}))
        self.assertEqual(other["bug_type"], "logic_error")


if __name__ == "__main__":
    unittest.main()
