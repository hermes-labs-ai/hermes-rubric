# Assess selected OpenTelemetry trace records with Hermes Rubric

Use this example to give Rubric a small, inspectable trace evidence packet. The OpenTelemetry Python SDK captures synthetic catalog work in memory. You choose one trace ID and the span IDs expected for the check. The adapter keeps the selected observations and an explicit allowlist of attribute keys and enum values. Span names, status descriptions, events, links, resources, and all other attributes stay outside the evidence packet.

A completed span establishes that the exporter captured a record. Its status code and allowlisted attributes are recorded observations. A successful task outcome still requires independent evidence. Missing, unfinished or duplicate records leave trace coverage partial. A recorded `ERROR` remains visible without being treated as missing evidence. The demo holds both cases before calling Rubric, then uses the public `assess` API on the complete fixture through an explicitly selected scripted backend. Trace coverage and Rubric's inspected-text coverage are separate fields.

Run from this directory with the tested public packages.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install 'opentelemetry-sdk==1.45.3' 'hermes-rubric==1.2.3'
python -B demo.py complete
python -B demo.py missing
python -B demo.py duplicate
python -B demo.py failed
python -B -m unittest -v test_trace_evidence
```

Package installation can use the public index. The demos and tests run offline after installation. Only the standalone demo CLI registers the scripted backend and scores the complete case. Calling `replay` from Python prepares the evidence packet and applies the trace holds without registering a backend. The CLI preserves Rubric's native assessment, citations, coverage, and receipt. The fixture score is scripted and illustrates the handoff. The tests verify selected-span isolation, including a matching span ID on another trace, and omissions of non-allowlisted fields and values.

For your own local readings, import `collect_trace_evidence` and `render_rubric_target` from `trace_evidence.py`, review the exact rendered text, and pass it to `hermes_rubric.assess` with your rubric and an explicitly authorized backend. Supply independently approved trace and span identities and replace the example attribute vocabulary with your own reviewed enum allowlist before adapting this to another workload. Exported IDs can carry correlation information. Check that the selected IDs and attribute values are suitable for the chosen backend.

[OpenTelemetry Python instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/) · [OpenTelemetry SDK 1.45.3](https://pypi.org/project/opentelemetry-sdk/1.45.3/) · [Hermes Rubric 1.2.3](https://pypi.org/project/hermes-rubric/1.2.3/)
