# Release checklist

Run from a clean release worktree at the exact candidate commit.

## Release workflow build

The PyPI workflow builds on Ubuntu 24.04 x86-64 with the full CPython version
in [publish.yml](.github/workflows/publish.yml). Pull requests that change the
lock, publishing workflow or package metadata run the same non-publishing
build on GitHub. To verify the lock locally, use these commands in a fresh
environment on that platform:

```bash
release_build_env="$(mktemp -d)" || exit 1
python -I -m venv "$release_build_env"
"$release_build_env/bin/python" -I -m pip --isolated install \
  --index-url https://pypi.org/simple --require-hashes --only-binary=:all: \
  --requirement .github/release-build-requirements.txt
"$release_build_env/bin/python" -I -m pip check
"$release_build_env/bin/python" -I -m build --no-isolation
"$release_build_env/bin/python" -I -m twine check dist/*
```

Refresh [the lock](.github/release-build-requirements.txt) when updating
the build tools or runner. Resolve Build, Hatchling and Twine in a fresh
environment for the target Python and platform. Record each resolved wheel's
exact version and SHA-256 digest, then verify the lock with the commands above.
Keep the package's runtime dependency ranges in `pyproject.toml`.

## Historical v1.1.0 checklist

The commands and versioned artifact names below record the v1.1.0 process.
Use the current locked workflow above for new package builds.

### Local gates

```bash
git diff --check
UV_CACHE_DIR=/tmp/hermes-rubric-uv-cache uv run --extra dev pytest -q
UV_CACHE_DIR=/tmp/hermes-rubric-uv-cache uv run --extra dev pytest -q tests/test_adversarial.py
UV_CACHE_DIR=/tmp/hermes-rubric-uv-cache uv run --extra dev ruff check \
  src/hermes_rubric/assessment.py src/hermes_rubric/errors.py \
  src/hermes_rubric/feedback.py src/hermes_rubric/inputs.py \
  src/hermes_rubric/models.py examples/portable_agent_assessment.py
UV_CACHE_DIR=/tmp/hermes-rubric-uv-cache uv build
```

The repository has known historical full-tree Ruff debt. New or modified v1.1 files must be clean; baseline debt must not be misreported as introduced by this release.

### Clean-wheel smoke

```bash
python -m venv /tmp/hermes-rubric-v110-smoke
/tmp/hermes-rubric-v110-smoke/bin/pip install dist/hermes_rubric-1.1.0-py3-none-any.whl
/tmp/hermes-rubric-v110-smoke/bin/python -c "from hermes_rubric import assess, assess_async, assess_path, assess_path_async, AssessmentResult, AssessmentError; print('imports-ok')"
/tmp/hermes-rubric-v110-smoke/bin/hermes-rubric --version
/tmp/hermes-rubric-v110-smoke/bin/hermes-rubric --help >/dev/null
```

Inspect the archives for the new modules and bundled class YAML files.

### Review

Perform one review against:

- backwards-compatible CLI behavior and legacy JSON keys;
- evidence, hedge, and source-authority invariants;
- truthful coverage and feedback semantics;
- public errors and exception chaining;
- version/docs/code consistency;
- absence of unsupported product or comparison claims.

After material fixes, run one re-review only.

### Publish

1. Merge the reviewed PR into `main`.
2. Build artifacts again from the exact merged commit if the merge changes the commit object.
3. Create annotated tag `v1.1.0` and push it.
4. Create the GitHub Release using `RELEASE-NOTES-v1.1.0.md` and attach wheel/sdist.
5. Let the repository's established trusted-publishing workflow publish PyPI, or use the established manual path only if that workflow is unavailable and current authorization covers it.

### Public verification

- Inspect the public tag and GitHub Release assets.
- Verify PyPI reports `1.1.0`.
- Install `hermes-rubric==1.1.0` in a fresh environment.
- Re-run imports and `hermes-rubric --version` from the public package.
