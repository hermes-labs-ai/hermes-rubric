# /// script
# requires-python = ">=3.10"
# dependencies = ["hermes-rubric==1.3.3"]
# ///
"""Make a local HTML companion to hermes-rubric kappa from two saved runs."""

import argparse
import json
from html import escape
from pathlib import Path

from hermes_rubric import __version__
from hermes_rubric.agreement import cohens_kappa


def unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def example(*scores):
    names = ["File named", "Test command", "Test output"]
    return {"per_dim_scores": [
        {"dim_name": name, "score": score} for name, score in zip(names, scores)
    ]}


def raw(run):
    items = run["per_dim_scores"]
    if not isinstance(items, list):
        raise TypeError("Expected a list of scores")
    scores = {}
    for item in items:
        if isinstance(item, dict) and "score" in item:
            name = item.get("dim_name") or item.get("name")
            if isinstance(name, str) and name.strip():
                scores[name] = item["score"]
    return scores


def number(value):
    return "Unavailable" if value is None else str(value)


def comparison(left, right):
    result = cohens_kappa(left, right, warn_stream=None)
    a, b = raw(left), raw(right)
    rows = []
    changed = 0
    for pair in result["per_dimension"]:
        name = pair["dim_name"]
        x, y = pair["score_run1"], pair["score_run2"]
        changed += a[name] != b[name]
        label = "Same score" if a[name] == b[name] else "Same bin" if x == y else "Changed bin"
        rows.append(
            f'<tr><th scope="row">{escape(name)}</th><td>{a[name]} → {b[name]}</td>'
            f'<td>{x} → {y}</td><td>{label}</td></tr>'
        )
    for key, scores, side in (("unmatched_run1", a, "A"), ("unmatched_run2", b, "B")):
        for name in result[key]:
            rows.append(
                f'<tr class="missing"><th scope="row">{escape(name)}</th>'
                f'<td>{side} only · {scores[name]}</td><td>—</td><td>Excluded</td></tr>'
            )
    limits = ", ".join(result["limitations"]) or "None reported"
    identity = " · ".join(f"{key} {value}" for key, value in result["identity"].items())
    coverage = []
    for run in (left, right):
        recorded = run.get("receipt", {}).get("pipeline", {}).get("coverage")
        status = (run.get("coverage", recorded) or {}).get("status")
        coverage.append(escape(str(status)) if status else "unknown")
    skipped = [len(run["per_dim_scores"]) - len(scores) for run, scores in ((left, a), (right, b))]
    omitted = (f" · Unscored rows omitted from table: A {skipped[0]}, B {skipped[1]}"
               if any(skipped) else "")
    n = result["matched_dims"]
    return f"""
    <div class="stats">
      <div>Raw scores changed<b>{changed} of {n}</b></div>
      <div>Matched κ<b>{number(result['matched_kappa'])}</b></div>
      <div>Overall κ<b>{number(result['mean_kappa'])}</b></div>
    </div>
    <table>
      <caption>Run A → run B · {n} shared scored checks</caption>
      <thead><tr><th>Check</th><th>Original</th><th>Bin</th><th>Result</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    <p><strong>Limits</strong> · {limits}{omitted}</p>
    <p><strong>Target coverage</strong> · A {coverage[0]} · B {coverage[1]}</p>
    <p><strong>Receipt checks</strong> · {identity}</p>"""


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f4f4ee;color:#152e30;font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:auto;padding:3rem 1rem}
header{font:700 .8rem monospace;letter-spacing:.12em;color:#08675e}
h1{font:normal clamp(2rem,6vw,3.6rem)/1.04 Georgia,serif;max-width:20ch;margin:.5em 0}
details{background:white;border:1px solid #ccd6cf;border-radius:12px;margin:1rem 0;padding:1rem}
summary{cursor:pointer;font-weight:700;font-size:1.1rem}
.stats{display:flex;flex-wrap:wrap;gap:1rem;padding:1rem 0}
.stats div{flex:1 1 110px;color:#155e58;background:#edf7f3;padding:.8rem;border-radius:8px}
b{display:block;font-size:clamp(1.1rem,3.5vw,1.65rem)}
table{border-collapse:collapse;width:100%;text-align:left;font-variant-numeric:tabular-nums}
caption{text-align:left;color:#506363;margin:.5rem 0}
td,th{padding:.65rem .25rem;border-bottom:1px solid #dbe2db}
thead{background:#163d40;color:white}
th[scope]{white-space:pre-wrap;unicode-bidi:isolate}
.missing{background:#fff3dc;color:#784312}
p,td,th{overflow-wrap:anywhere}
p{margin:.7em 0}
@media(max-width:550px){details{padding:.7rem}table{font-size:.82rem;table-layout:fixed}
th:first-child{width:26%}th:last-child{width:29%}.stats{gap:.4rem}.stats div{font-size:.85rem}}
"""


def render(runs=None):
    if runs is None:
        title = "How can every score change and κ stay at 1?"
        first = example(2.6, 9.6, 2)
        cases = [
            ("Different scores, same bins", first, example(3.4, 10, 2.4)),
            ("Remove the test output check", first, example(3.4, 10)),
            ("Move one score across a boundary", first, example(3.6, 10, 2.4)),
            ("Give every check the same score", example(3, 3, 3), example(3, 3, 3)),
        ]
        intro = "Synthetic scores. Expand each case to see what changes. No judge ran."
    else:
        title = "Where did the judges agree?"
        cases = [("Saved assessments", *runs)]
        intro = "Local report. Check names and scores may be sensitive."
        if runs[0] == runs[1]:
            intro += (" <strong>Identical assessment records.</strong> Check whether you selected "
                      "the same run twice before interpreting agreement.")
    panels = "".join(
        f'<details{" open" if i == 0 else ""}><summary>{label}</summary>{comparison(a, b)}</details>'
        for i, (label, a, b) in enumerate(cases)
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Hermes Rubric</title><style>{STYLE}</style></head>
<body><main><header>HERMES RUBRIC · {escape(__version__)}</header>
<h1>{title}</h1><p>{intro}</p>
<p>Cohen’s κ compares rounded scores on shared check names, adjusting for chance.
For example, 2.6 and 3.4 both round to 3. Halfway values round to the even integer.</p>
{panels}
<p>Matched κ covers the overlap. Overall κ is the report’s mean_kappa field.
It disappears for partial overlap, unscored rows, incomplete reported coverage
or a source layout recorded on only one side. If both runs always use the same
single bin, chance agreement is already 100% and κ is undefined.</p>
<p>Unknown identity means the files lack evidence for that comparison.
Check the inputs and settings separately. Agreement cannot show that either judge was right.</p>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="Two JSON files, or omit both for the demo")
    parser.add_argument("--out", type=Path, required=True, help="New local HTML file")
    args = parser.parse_args()
    if len(args.files) not in (0, 2):
        parser.error("Supply both assessments or neither")
    try:
        page = render([load(path) for path in args.files] if args.files else None)
        data = page.encode("utf-8")
        with args.out.open("xb") as output:
            output.write(data)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        parser.error("Cannot compare these runs. Check the JSON, dimensions and input identities with hermes-rubric kappa.")
    except OSError as error:
        parser.error(error.strerror)


if __name__ == "__main__":
    main()
