# Hermes Rubric 1.3.0

Render a saved assessment as Markdown with the installed CLI. The report shows
coverage, scores, citations, hedged dimensions, and receipt details. Rendering
uses the saved JSON and runs offline.

```sh
python -m pip install hermes-rubric==1.3.0
hermes-rubric render assessment.json --out assessment.md
```

The [offline quickstart](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.0/docs/quickstart.md#create-a-markdown-report-offline)
compares three saved assessments. The partial-coverage example scores 9/10.
The example CI policy holds it for wider inspection. Your CI supplies the
decision policy. The renderer writes a report from the recorded assessment.

The release also includes input validation for
[oversized scores](https://github.com/hermes-labs-ai/hermes-rubric/pull/84) and
[stored hedge dimension IDs](https://github.com/hermes-labs-ai/hermes-rubric/pull/88).
