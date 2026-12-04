"""Replay synthetic saved responses through the public evaluate_agent entry point."""

import asyncio
import json
from dataclasses import asdict

from agent_framework import AgentResponse, EvalResults, Message, evaluate_agent

from examples.agent_framework.hermes_evaluator import HermesEvaluator
from examples.gitlab.assess_fixture import QUOTES, RUBRIC, FixtureBackend
from hermes_rubric import AssessmentResult
from hermes_rubric.backends import register

APPROVED = "\n".join(QUOTES.values())
QUERY = "Summarize the fictional inventory manifest for review."


class ContractBackend(FixtureBackend):
    name = "agent-framework-contract-fixture"

    def call(self, prompt, max_tokens=2048):
        if "Synthetic provider failure." in prompt:
            raise RuntimeError("Synthetic provider failure.")
        return super().call(prompt, max_tokens)


def caller_pass_rule(assessment: AssessmentResult) -> bool:
    # This review gate belongs to the caller and applies just to this fixture.
    return assessment.coverage.status == "complete" and assessment.aggregate >= 8


async def run_demo() -> EvalResults:
    register(ContractBackend(), replace=True)
    texts = (
        APPROVED,
        APPROVED + "\n" + "Additional fictional note. " * 12,
        "Synthetic provider failure.\n" + APPROVED,
    )
    responses = [AgentResponse(messages=[Message("assistant", [text])]) for text in texts]
    (result,) = await evaluate_agent(
        responses=responses,
        queries=[QUERY] * len(responses),
        tools=[],
        evaluators=HermesEvaluator(
            rubric=RUBRIC, backend=ContractBackend.name, pass_when=caller_pass_rule, target_window_bytes=128,
        ),
        eval_name="Hermes Rubric evidence replay",
    )
    return result


if __name__ == "__main__":
    result = asyncio.run(run_demo())
    print(json.dumps({
        "attempted_items": len(result.items),
        "framework_total": result.total,
        "result_counts": result.result_counts,
        "all_passed": result.all_passed,
        "items": [asdict(item) for item in result.items],
    }, indent=2))
