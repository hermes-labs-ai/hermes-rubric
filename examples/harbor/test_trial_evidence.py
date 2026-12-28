"""Controls for the saved Harbor trial evidence example."""

import json
import unittest
from unittest.mock import Mock, patch

from trial_evidence import assess_trial, inspect_trial, render_rubric_target


def trial(**changes):
    fixture = {
        "task_name": "fictional task",
        "trial_name": "fictional trial",
        "trial_uri": "file:///fictional/trial",
        "task_id": {"path": "fictional/task"},
        "config": {"task": {"path": "fictional/task"}, "extra_instructions": ["PRIVATE TEXT"]},
        "agent_info": {"name": "fixture", "version": "1"},
        "task_checksum": "fictional",
        "started_at": "2026-12-01T00:00:00Z",
        "finished_at": "2026-12-01T00:01:00Z",
        "verifier_result": {"rewards": {"reward": 0, "another_metric": 30}},
    }
    return json.dumps({**fixture, **changes}).encode()


def exception(name):
    return {
        "exception_type": name,
        "exception_message": "PRIVATE MESSAGE",
        "exception_traceback": "PRIVATE TRACEBACK",
        "occurred_at": "2026-12-01T00:00:59Z",
    }


class TrialEvidenceTests(unittest.TestCase):
    def test_zero_is_a_ready_recorded_reward_and_projection_omits_other_fields(self):
        report = inspect_trial(trial())
        target = render_rubric_target(report)
        self.assertEqual(report["state"], "ready_for_assessment")
        self.assertEqual(report["selected_reward"], 0)
        for omitted in ("PRIVATE", "fictional", "another_metric"):
            self.assertNotIn(omitted, target)

    def test_missing_selected_reward_holds_even_when_other_rewards_exist(self):
        report = inspect_trial(trial(), reward_key="missing")
        self.assertTrue(report["harbor_reward_valid"])
        self.assertFalse(report["selected_reward_present"])
        self.assertEqual(report["state"], "held_unscored_trial")

    def test_null_reward_map_is_an_unscored_native_result(self):
        report = inspect_trial(trial(verifier_result={"rewards": None}))
        self.assertEqual(report["state"], "held_unscored_trial")
        self.assertFalse(report["harbor_reward_valid"])

    def test_large_finite_integer_reward_does_not_require_float_conversion(self):
        large = 10**400
        report = inspect_trial(trial(verifier_result={"rewards": {"reward": large}}))
        self.assertEqual(report["selected_reward"], large)

    def test_no_finish_holds_the_trial(self):
        report = inspect_trial(trial(finished_at=None))
        self.assertEqual(report["state"], "held_incomplete_trial")
        with self.assertRaisesRegex(ValueError, "held"):
            render_rubric_target(report)

    def test_native_step_failure_is_held_when_trial_exception_is_absent(self):
        data = trial(step_results=[
            {"step_name": "fixture step", "exception_info": exception("NonZeroAgentExitCodeError")},
        ])
        report = inspect_trial(data)
        self.assertFalse(report["trial_exception_recorded"])
        self.assertFalse(report["harbor_reward_valid"])
        self.assertEqual(report["step_exceptions"], 1)
        self.assertEqual(report["state"], "held_recorded_exception")
        self.assertIsNone(report["selected_reward"])

    def test_native_reward_validity_survives_conservative_error_hold(self):
        report = inspect_trial(trial(exception_info=exception("AgentTimeoutError")))
        self.assertTrue(report["harbor_reward_valid"])
        self.assertEqual(report["state"], "held_recorded_exception")
        self.assertIsNone(report["selected_reward"])

    def test_invalid_and_ambiguous_data_are_rejected_without_echoing_contents(self):
        for invalid in (b"{invalid PRIVATE}", b'{"id": "PRIVATE", "id": "duplicate"}', b"[]"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "^Invalid saved Harbor result$"):
                inspect_trial(invalid)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            inspect_trial(trial(), expected_sha256="different")

    def test_non_numeric_rewards_never_become_valid_zeros(self):
        for invalid in (False, "0", float("inf")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "finite JSON number"):
                inspect_trial(trial(verifier_result={"rewards": {"reward": invalid}}))

    def test_review_api_holds_before_call_and_preserves_returned_receipt(self):
        receipt = {"schema_version": "fixture", "coverage": {}, "receipt": {"check": "fixture"}}
        assessment = Mock()
        assessment.to_dict.return_value = receipt
        with patch("hermes_rubric.assess", return_value=assessment) as assess:
            held = assess_trial(trial(finished_at=None), rubric={}, backend="fixture")
            self.assertIsNone(held["assessment"])
            assess.assert_not_called()
            ready = assess_trial(trial(), rubric={}, backend="fixture")
            self.assertEqual(ready["assessment"], receipt)
            self.assertEqual(assess.call_args.kwargs["backend"], "fixture")
            self.assertNotIn("PRIVATE", assess.call_args.args[0])
        for backend in ("", "auto", "   "):
            with self.subTest(backend=backend), self.assertRaisesRegex(ValueError, "explicit"):
                assess_trial(trial(), rubric={}, backend=backend)


if __name__ == "__main__":
    unittest.main()
