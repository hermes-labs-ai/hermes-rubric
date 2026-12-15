"""hermes-rubric CLI entry point."""

import argparse
import json
import os
import sys
from contextlib import ExitStack, contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import get_args

from . import __version__, backends
from .assessment import assess_path
from .errors import AssessmentError
from .preambles import SCOPE_CHOICES
from .synthesize import load_pinned


@contextmanager
def _backend_diagnostics(*, console=False):
    """Yield the JSON destination while providers and their children use stderr."""
    stdout = sys.stdout
    with ExitStack() as stack:
        output = stdout
        if stdout is not None:
            stdout.flush()
            destination = 2
            if sys.stderr is None:
                destination = stack.enter_context(open(os.devnull, "wb")).fileno()
            saved = os.dup(1)
            if console:
                # The CLI owns this process. Keep fd 1 redirected through exit
                # so buffered native output and shutdown hooks cannot reach JSON.
                output = stack.enter_context(os.fdopen(
                    saved, "w", encoding=stdout.encoding, errors=stdout.errors,
                ))
                os.dup2(destination, 1)
            else:
                # Defer JSON until the caller's descriptor has been restored.
                output = StringIO()
                stack.callback(os.close, saved)
                inheritable = os.get_inheritable(1)
                # Python's flush doesn't drain C stdio. Flush on both sides of
                # the handoff so existing caller output keeps its destination.
                import ctypes
                fflush = ctypes.CDLL("ucrtbase" if os.name == "nt" else None).fflush
                fflush.argtypes = [ctypes.c_void_p]
                fflush(None)
                os.dup2(destination, 1)
                stack.callback(os.dup2, saved, 1, inheritable=inheritable)
                stack.callback(fflush, None)
                stack.callback(stdout.flush)
        with redirect_stdout(sys.stderr):
            yield output
    if not console and stdout is not None:
        stdout.write(output.getvalue())


def console_main() -> None:
    """Run in a dedicated CLI process, including python -m hermes_rubric.cli."""
    main(_console=True)


def main(*, _console=False) -> None:
    # Subcommand routing. The default ("score" — no subcommand) preserves
    # the v0.1.x argv shape exactly.
    if len(sys.argv) > 1 and sys.argv[1] == "backends":
        listing = argparse.ArgumentParser(
            prog="hermes-rubric backends",
            description=(
                "List registered backend names as JSON. Imports installed backend plugins. "
                "Only install trusted plugins. Does not test provider availability."
            ),
        )
        listing.parse_args(sys.argv[2:])
        with _backend_diagnostics(console=_console) as output:
            print(json.dumps(backends.list_backends()), file=output)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "render":
        from . import report
        sys.exit(report.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "kappa":
        from . import agreement
        sys.exit(agreement.main(sys.argv[2:]))

    parser = argparse.ArgumentParser(
        prog="hermes-rubric",
        description="Evidence-first structured scoring. Synthesizes rubric, collects evidence, then scores.",
        epilog="Other commands: backends (registered names), render RESULT [--out REPORT.md] (offline Markdown); kappa (agreement).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument("--intent", default=None, help="One-sentence goal for the scoring (optional when --artifact-class or --pin-rubric is set)")
    parser.add_argument("--context", default=None, help="Path to context file(s) used for rubric synthesis (optional when --artifact-class or --pin-rubric is set)")
    parser.add_argument("--target", required=True, help="Path to file or directory to score")
    parser.add_argument("--target-type", default="document", help="Type label for the target (e.g. paper, tool, repo)")
    parser.add_argument("--out", default=None, help="Output JSON file path. Defaults to stdout.")
    parser.add_argument(
        "--backend",
        metavar="NAME",
        help=(
            "Select a built-in backend (" + ", ".join(get_args(backends.BackendName)) + ") "
            "or a trusted installed plugin by registered name. Run 'hermes-rubric backends' "
            "to list names. Automatic selection only tries claude-cli then ollama-local."
        ),
    )
    parser.add_argument("--verbose", action="store_true", help="Print stage progress to stderr")
    parser.add_argument("--batch", action="store_true",
                        help="Batch evidence + score into one LLM call per stage. "
                             "Falls back to per-dim on parse failure or oversize prompt.")
    parser.add_argument("--target-window-bytes", type=int, default=8000,
                        help="Max bytes of target content visible during evidence collection. "
                            "Files exceeding this trigger a stderr warning. Default: 8000.")
    parser.add_argument("--context-window-bytes", type=int, default=8000,
                        help="Max bytes of context supplied to rubric synthesis. "
                             "Independent of --target-window-bytes. Default: 8000.")
    parser.add_argument("--scope-class", choices=list(SCOPE_CHOICES), default=None,
                        help="Tag the target's kind so the synthesizer judges it on "
                             "the right axes (gate-plan / sweep-plan / results-bundle). "
                             "Absorbs the hermes-rubric-blinded wrapper.")
    parser.add_argument("--intent-debias", action="store_true",
                        help="Prepend a debias preamble that neutralizes valence-loaded "
                             "framing in the intent (e.g. 'sound', 'ready', 'rigorous').")
    parser.add_argument("--artifact-class", default=None,
                        help="Use a deterministic class template for the rubric instead of "
                             "LLM synthesis. Available: social-post, show-hn-post, linkedin-post, "
                             "outreach-email, repo-readme. Stage 1 is bypassed; dim set is fixed "
                             "across runs.")
    parser.add_argument(
        "--pin-rubric",
        default=None,
        metavar="PATH",
        help="Score against a rubric from a prior JSON result. Stage 1 is bypassed "
             "and the rubric hash remains identical for comparable re-grades.",
    )

    args = parser.parse_args()

    if args.pin_rubric and args.artifact_class:
        parser.error("--pin-rubric and --artifact-class are mutually exclusive")

    pinned_rubric = None
    rubric_provenance = None
    if args.pin_rubric:
        try:
            pinned_rubric = load_pinned(args.pin_rubric)
        except (OSError, TypeError, ValueError) as exc:
            print(f"ERROR in Stage 1 (pinned rubric load): {exc}", file=sys.stderr)
            sys.exit(2)
        rubric_provenance = f"pinned:{args.pin_rubric}"
        if not args.intent:
            args.intent = pinned_rubric.get("rubric_intent")

    # Validate: synthesis needs intent and context; deterministic sources do not.
    if not args.artifact_class and not args.pin_rubric:
        if not args.intent:
            parser.error("--intent is required when --artifact-class/--pin-rubric is not set")
        if not args.context:
            parser.error("--context is required when --artifact-class/--pin-rubric is not set")
    else:
        # Deterministic rubric sources can use the target as evidence context.
        if not args.intent:
            args.intent = f"Score against the {args.artifact_class} class template."
        if not args.context:
            args.context = args.target  # use target as its own context for evidence collection

    def log(msg: str) -> None:
        if args.verbose:
            print(f"[hermes-rubric] {msg}", file=sys.stderr)

    # Resolve stdout aliases while fd 1 still names the original destination.
    # Opening /dev/stdout after redirection would put the report in the logs.
    out_path = Path(args.out).expanduser() if args.out else None
    to_stdout = False
    if out_path is not None and os.name == "posix":
        for alias in ("/dev/stdout", "/dev/fd/1", "/proc/self/fd/1"):
            try:
                if out_path.samefile(alias):
                    to_stdout = True
                    break
            except OSError:
                # The output path or device may not exist yet.
                continue

    with _backend_diagnostics(console=_console) as output:
        # Resolve explicit plugin names before reading the target. Automatic
        # selection stays limited to the two existing local backends.
        if (
            args.backend is not None
            and args.backend not in get_args(backends.BackendName)
            and (not args.backend or args.backend not in backends.list_backends())
        ):
            parser.error(f"unknown backend {args.backend!r}. Run 'hermes-rubric backends' to list registered names.")

        try:
            result = assess_path(
                args.target,
                intent=args.intent,
                context_path=args.context,
                target_type=args.target_type,
                rubric=pinned_rubric,
                artifact_class=args.artifact_class,
                backend=args.backend,
                batch=args.batch,
                target_window_bytes=args.target_window_bytes,
                context_window_bytes=args.context_window_bytes,
                scope_class=args.scope_class,
                intent_debias=args.intent_debias,
                _progress=log,
                _rubric_provenance=rubric_provenance,
            )
        except AssessmentError as exc:
            if exc.stage in {"backend", "input"}:
                print(f"ERROR: {exc}", file=sys.stderr)
                sys.exit(1)
            if exc.stage == "rubric":
                label = "class template load" if args.artifact_class else "rubric synthesis"
                print(f"ERROR in Stage 1 ({label}): {exc}", file=sys.stderr)
                sys.exit(2)
            if exc.stage == "evidence":
                print(f"ERROR in Stage 2 (evidence collection): {exc}", file=sys.stderr)
                sys.exit(3)
            label = "scoring" if exc.stage == "score" else exc.stage
            print(f"ERROR in Stage 3 ({label}): {exc}", file=sys.stderr)
            sys.exit(4)

        output_json = result.to_json()
        if to_stdout:
            output.write(output_json)
        elif out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output_json)
            log(f"Output written to {out_path}")
        else:
            print(output_json, file=output)


if __name__ == "__main__":
    console_main()
