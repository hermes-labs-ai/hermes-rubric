"""Run the GitLab job commands in separate directories against synthetic inputs."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

import yaml
from gate_receipt import check

EXAMPLE = Path(__file__).resolve().parent
PIPELINE_ENV = {
    "CI_PIPELINE_ID": "123",
    "CI_COMMIT_SHA": "1111111111111111111111111111111111111111",
}
NETWORK_GUARD = """
import sys
def reject_network(event, args):
    if event.startswith("socket."):
        raise RuntimeError("network access forbidden in local fixture replay")
sys.addaudithook(reject_network)
"""


def run_job(directory, environment, *command):
    return subprocess.run(
        [sys.executable, *command],
        cwd=directory,
        env=environment,
        check=False,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=15,
    )


def check_job_contract():
    config = yaml.safe_load((EXAMPLE / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    producer, gate = config["assess_fixture"], config["gate_receipt"]
    if (
        config["stages"] != ["assess", "gate"]
        or producer["stage"] != "assess"
        or gate["stage"] != "gate"
        or producer["artifacts"]["paths"] != ["out/assessment.json"]
        or gate["needs"] != [{"job": "assess_fixture", "artifacts": True}]
        or producer["script"][-1] != "python assess_fixture.py approved.txt out/assessment.json"
        or gate["script"] != ["python gate_receipt.py out/assessment.json approved.txt"]
    ):
        raise RuntimeError("GitLab job commands or artifact contract changed")


def check_import_binding(directory, environment):
    program = """
from hermes_rubric.backends import get_backend, register
class ExistingBackend:
    name = "gitlab-receipt-fixture"
    def model_id(self): return "host-fixture"
    def availability(self): return True
    def call(self, prompt, max_tokens=2048): raise AssertionError("unexpected host call")
host = ExistingBackend()
register(host)
import assess_fixture
if get_backend(host.name) is not host:
    raise RuntimeError("import replaced the host's registered backend")
"""
    result = run_job(directory, environment, "-c", program)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())


def replay(work):
    check_job_contract()
    producer = work / "producer"
    gate = work / "gate"
    producer.mkdir()
    gate.mkdir()
    for destination, script in [(producer, "assess_fixture.py"), (gate, "gate_receipt.py")]:
        shutil.copyfile(EXAMPLE / script, destination / script)
        shutil.copyfile(EXAMPLE / "approved.txt", destination / "approved.txt")
    guard = work / "offline"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(NETWORK_GUARD, encoding="utf-8")
    environment = dict(os.environ, PYTHONPATH=str(guard), **PIPELINE_ENV)
    check_import_binding(producer, environment)

    def produce(name, *controls):
        artifact = f"out/{name}.json"
        result = run_job(producer, environment, "assess_fixture.py", *controls, artifact)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())
        (gate / "out").mkdir(exist_ok=True)
        shutil.copyfile(producer / artifact, gate / artifact)
        payload = (gate / artifact).read_bytes()
        if payload != (producer / artifact).read_bytes():
            raise RuntimeError("artifact changed during transfer")
        return artifact, json.loads(payload)

    def control(name, artifact, expected, reason, overrides=None):
        result = run_job(
            gate, environment | (overrides or {}), "gate_receipt.py", artifact, "approved.txt",
        )
        output = (result.stdout + result.stderr).strip()
        if result.returncode != expected or reason not in output:
            raise RuntimeError(f"{name}: unexpected result {result.returncode}: {output}")
        return {"case": name, "exit": result.returncode, "output": output}

    accepted, complete = produce("assessment", "approved.txt")
    approved = (gate / "approved.txt").read_bytes()
    native_result = deepcopy(complete)
    check(complete, approved, PIPELINE_ENV["CI_PIPELINE_ID"], PIPELINE_ENV["CI_COMMIT_SHA"])
    if complete != native_result:
        raise RuntimeError("the verification policy mutated the caller's native result")
    results = [control("complete native receipt", accepted, 0, "PASS")]
    (producer / "changed.txt").write_bytes(
        (producer / "approved.txt").read_bytes() + b"Unapproved extra line.\n"
    )
    changed, changed_payload = produce("changed", "changed.txt")
    if changed_payload["assessment"]["aggregate"] != complete["assessment"]["aggregate"]:
        raise RuntimeError("changed control no longer has the same passing score")
    results.append(control("different high-scoring target", changed, 1, "different approved target"))
    partial, partial_payload = produce("partial", "--target-window-bytes", "50", "approved.txt")
    if partial_payload["assessment"]["coverage"]["status"] != "partial":
        raise RuntimeError("window control did not produce a native partial receipt")
    results.append(control("partial native receipt", partial, 1, "coverage"))
    results.append(control("stale pipeline", accepted, 1, "different pipeline", {"CI_PIPELINE_ID": "124"}))
    results.append(control("stale commit", accepted, 1, "different commit", {"CI_COMMIT_SHA": "2" * 40}))
    results.append(control("missing artifact", "out/missing.json", 1, "HOLD"))

    def check_modified(name, modify, reason):
        packet = deepcopy(complete)
        modify(packet["assessment"])
        (gate / accepted).write_text(json.dumps(packet), encoding="utf-8")
        results.append(control(name, accepted, 1, reason))

    def change_rubric(assessment):
        assessment["rubric"]["dimensions"][0]["weight"] = 2

    def mistype_coverage(assessment):
        assessment["coverage"]["considered_sources"] = True
        assessment["receipt"]["pipeline"]["coverage"]["total_sources"] = 1.0

    def mistype_citation(assessment):
        assessment["evidence_citations"][0]["citations"][0]["evidence_id"] = True

    def change_citation_location(assessment):
        assessment["evidence_citations"][0]["citations"][0]["location"] = "S1:E1 — Wrong location"

    check_modified("changed embedded rubric", change_rubric, "different frozen rubric")
    check_modified("malformed coverage counters", mistype_coverage, "coverage")
    check_modified("malformed citation ID", mistype_citation, "canonical citation")
    check_modified("incorrect citation location", change_citation_location, "canonical citation")
    (gate / accepted).write_bytes(b"{broken JSON")
    results.append(control("malformed artifact", accepted, 1, "HOLD"))
    (gate / accepted).write_bytes(b'{"assessment": {}, "assessment": {}}')
    results.append(control("duplicate artifact field", accepted, 1, "duplicate JSON field"))

    report = {
        "package": complete["assessment"]["receipt"]["tool_version"],
        "network": "Python socket audit guard in both jobs",
        "approved_target_sha256": hashlib.sha256(approved).hexdigest(),
        "checks": ["GitLab job configuration", "import preserves host backend", "policy preserves native result"],
        "cases": results,
    }
    print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="gitlab-rubric-replay-", dir=args.scratch) as directory:
        replay(Path(directory))


if __name__ == "__main__":
    main()
