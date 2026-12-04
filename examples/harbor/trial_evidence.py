"""Prepare narrow Hermes Rubric evidence from one saved Harbor trial."""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from harbor.models.trial.result import TrialResult


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field in Harbor result")
    return fields


def inspect_trial(
    data: bytes,
    *,
    reward_key: str = "reward",
    expected_sha256: str | None = None,
) -> dict:
    """Validate native structure, then project only selected scalar evidence."""
    digest = sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("Saved Harbor result does not match its expected SHA-256")
    try:
        raw = json.loads(data, object_pairs_hook=_unique_fields)
        trial = TrialResult.model_validate(raw)
    except ValueError:
        # Validation errors can include raw inputs and local paths.
        raise ValueError("Invalid saved Harbor result") from None

    trial_error = trial.exception_info is not None
    step_errors = sum(step.exception_info is not None for step in trial.step_results or ())
    start, finish = trial.started_at, trial.finished_at
    completed = start is not None and finish is not None
    if completed:
        if start.utcoffset() is None or finish.utcoffset() is None or finish < start:
            raise ValueError("Invalid Harbor trial timestamps")

    raw_rewards = (raw.get("verifier_result") or {}).get("rewards", {})
    selected = raw_rewards.get(reward_key)
    if selected is not None:
        native_reward = trial.verifier_result.rewards[reward_key]
        if type(selected) not in (int, float) or not isfinite(native_reward):
            raise ValueError("Selected Harbor reward must be a finite JSON number")

    reward_valid = trial.reward_valid
    if trial_error or step_errors:
        state = "held_recorded_exception"
    elif not completed:
        state = "held_incomplete_trial"
    elif not reward_valid or selected is None:
        state = "held_unscored_trial"
    else:
        state = "ready_for_assessment"

    return {
        "state": state,
        "artifact_sha256": digest,
        "has_start_and_finish": completed,
        "trial_exception_recorded": trial_error,
        "step_records": len(trial.step_results or ()),
        "step_exceptions": step_errors,
        "harbor_reward_valid": reward_valid,
        "selected_reward_present": selected is not None,
        "selected_reward": selected if state == "ready_for_assessment" else None,
    }


def render_rubric_target(evidence: Mapping) -> str:
    """Format bounded evidence after the caller has inspected the packet."""
    if evidence["state"] != "ready_for_assessment":
        raise ValueError("Harbor evidence is held")
    return (
        "# Selected Harbor trial evidence\n"
        "Observation type: verifier result from a saved Harbor trial\n"
        "Task outcome beyond the saved trial record: unverified\n"
        f"Trial evidence:\n{json.dumps(dict(evidence), indent=2, sort_keys=True)}\n"
    )


def assess_trial(
    data: bytes,
    *,
    rubric: dict,
    backend: str,
    reward_key: str = "reward",
    expected_sha256: str | None = None,
) -> dict:
    """Pass a ready packet to an explicitly selected Hermes Rubric backend."""
    if backend.strip().lower() in {"", "auto"}:
        raise ValueError("Select an explicit Hermes Rubric backend")
    evidence = inspect_trial(data, reward_key=reward_key, expected_sha256=expected_sha256)
    if evidence["state"] != "ready_for_assessment":
        return {"evidence": evidence, "assessment": None}

    from hermes_rubric import assess

    result = assess(
        render_rubric_target(evidence),
        target_name=f"harbor:{evidence['artifact_sha256']}",
        target_type="trial-result",
        rubric=rubric,
        backend=backend,
    )
    return {"evidence": evidence, "assessment": result.to_dict()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="Harbor trial result.json to read")
    parser.add_argument("--reward", default="reward", help="select a single verifier reward")
    parser.add_argument("--sha256", help="require this artifact SHA-256")
    args = parser.parse_args()
    try:
        evidence = inspect_trial(
            args.result.read_bytes(), reward_key=args.reward, expected_sha256=args.sha256
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Harbor evidence could not be prepared: {exc}\n")
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
