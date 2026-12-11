# Hermes Rubric with Microsoft Agent Framework

Use the public [Python evaluation API](https://learn.microsoft.com/agent-framework/agents/evaluation) to assess saved assistant text with Hermes Rubric. The example passes saved synthetic responses to `evaluate_agent`, retains the full Hermes result in the score sample, and exposes typed dimensions when their scores and weights fit the framework's integer fields.

**Current install status.** A fresh install that resolves OpenTelemetry API 1.46.0
fails when Agent Framework Core 1.26.0 imports its logger. The replay requires
an upstream compatibility fix or a release that includes it. The commands
below document the replay for a compatible environment.

Run from the repository root with Python 3.12 and the pinned [Agent Framework Core](https://pypi.org/project/agent-framework-core/1.26.0/) and [Hermes Rubric](https://pypi.org/project/hermes-rubric/1.2.3/) releases.

```sh
python -m pip install -r examples/agent_framework/requirements.txt
python -m examples.agent_framework.demo
```

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/hermes-labs-ai/hermes-rubric/blob/main/examples/agent_framework/agent_framework_replay.ipynb)

To run the same replay in a hosted notebook, open [`agent_framework_replay.ipynb`](agent_framework_replay.ipynb) in Google Colab. It installs the pinned releases with [OpenTelemetry API 1.46.1](https://pypi.org/project/opentelemetry-api/1.46.1/), checks out this example at a fixed commit, and needs no API key.

The scripted backend and saved responses need no agent run, API key, or provider connection. The fixture's caller-defined policy passes the complete case and fails the partial case while preserving its score and coverage details. A scripted provider failure produces an error item with an empty score list. Compare `attempted_items` with the framework's `total`, which counts only pass and fail. See the [pinned framework result contract](https://github.com/microsoft/agent-framework/blob/afb2000e3f724272deb81e2cbe5c6384ba6818ae/python/packages/core/agent_framework/_evaluation.py#L309-L505).

For your own text responses, supply a rubric, an explicit Hermes backend, and a `pass_when` predicate. The predicate alone sets pass or fail. It can read the complete Hermes assessment, including coverage. For advisory scoring, call `hermes_rubric.assess_async` directly and keep its measurement outside Agent Framework pass/fail totals. An Agent Framework score with `passed=None` does not establish a native ungated item status.

The example uses an experimental evaluation API. It assesses the assistant text from each item and the item's optional context. The backend you choose may receive that text, and the output can retain cited evidence. Keep sensitive material within an approved backend and artifact store.
