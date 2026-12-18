"""Command-line interface. Standard output contains only the requested artifact or report."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import asdict
from pathlib import Path

from .. import __version__
from .adapters import available
from .engine import _transfer_plan, apply, brief, check, compose, learn, plan, rank
from .io import dumps, ensure_destination, load_record, write_file
from .model import PRESETS, StyleError


def parse_axes(values, option="--axis NAME=LEVEL"):
    result = {}
    for raw in values:
        key, sep, value = raw.partition("=")
        if not (sep and key and value) or key in result:
            label = "feature" if option.startswith("--feature") else "axis"
            raise StyleError(f"Use {option} once per {label}")
        result[key] = value
    return result


def parser():
    cli = argparse.ArgumentParser(
        prog="stylecast", description="Transfer form while keeping target content."
    )
    cli.add_argument("--version", action="version", version=f"StyleCast {__version__}")
    sub = cli.add_subparsers(dest="command", required=True)
    domain = sub.add_parser("domains", help="List adapters, axes and supported extensions")
    domain.add_argument("--json", action="store_true", help="Include full feature definitions")
    domain.add_argument("--domain", "-d", help="Filter by domain")
    profile = sub.add_parser("learn", help="Learn a content-free profile from local files")
    profile.add_argument("references", nargs="+", type=Path)
    mix = sub.add_parser("compose", help="Take selected axes from other profiles")
    mix.add_argument("profile", type=Path)
    mix.add_argument("--take", action="append", required=True, metavar="AXIS=PROFILE")
    planning = sub.add_parser("plan", help="Compile a profile into a reusable JSON plan")
    planning.add_argument("profile", type=Path)
    planning.add_argument(
        "--target", "-t", type=Path, help="Anchor interpolated goals to this draft"
    )
    guide = sub.add_parser("brief", help="Render an Agent-facing Markdown guide")
    guide.add_argument("contract", type=Path, metavar="PLAN")
    rewrite = sub.add_parser("apply", help="Apply a bound plan to a fresh output")
    rewrite.add_argument("contract", type=Path, metavar="PLAN")
    run = sub.add_parser("transfer", help="Learn, plan, apply and verify in one step")
    audit = sub.add_parser("check", help="Check an Agent's candidate against a plan")
    audit.add_argument("contract", type=Path, metavar="PLAN")
    audit.add_argument("candidate", type=Path)
    audit.add_argument("--target", "-t", type=Path, help="Original draft, for baseline subtraction")
    audit.add_argument(
        "--require-invariant", action="store_true", help="Require an unchanged domain invariant"
    )
    ranking = sub.add_parser("rank", help="Choose from checked candidates by plan adherence")
    ranking.add_argument("contract", type=Path, metavar="PLAN")
    ranking.add_argument("candidates", type=Path, nargs="+")
    ranking.add_argument("--target", "-t", type=Path)
    ranking.add_argument("--require-invariant", action="store_true")
    export = sub.add_parser(
        "export-skill", help="Copy a self-contained Skill into a new stylecast/ folder"
    )
    export.add_argument("parent", type=Path)
    for cmd in (profile, run):
        cmd.add_argument("-d", "--domain", help="Override filename routing (see domains)")
    for cmd in (planning, run):
        cmd.add_argument(
            "--strength", "-s", default="balanced", help="0..100 or " + ", ".join(PRESETS)
        )
        cmd.add_argument(
            "--axis",
            "-a",
            action="append",
            default=[],
            metavar="NAME=LEVEL",
            help="Override one axis. Repeat for more, use 0 to keep the baseline",
        )
        cmd.add_argument(
            "--feature",
            "-f",
            action="append",
            default=[],
            metavar="NAME=LEVEL",
            help="Override a single feature. Takes precedence over its axis. Repeatable",
        )
    for cmd in (run, rewrite):
        cmd.add_argument("target", type=Path)
        cmd.add_argument("--report", type=Path, help="Write the JSON report to a file")
    run.add_argument("--plan-out", type=Path, help="Also save the bound plan")
    for cmd in (run, rewrite, audit, ranking):
        cmd.add_argument(
            "--reference",
            "-r",
            dest="references",
            type=Path,
            required=cmd in (run, ranking),
            action="append",
            default=[],
            help="Original reference for overlap checks. Repeatable",
        )
        cmd.add_argument(
            "--require", dest="required", action="append", default=[], metavar="LITERAL"
        )
        cmd.add_argument(
            "--forbid", dest="forbidden", action="append", default=[], metavar="LITERAL"
        )
        cmd.add_argument(
            "--min-score", type=float, help="Reject results below this adherence score"
        )
        cmd.add_argument(
            "--keep-numbers",
            action="store_true",
            help="Require the same visible number and percentage counts as the target",
        )
        if cmd is ranking:
            continue
        cmd.add_argument(
            "--require-references",
            action="store_true",
            help="Fail if any learned reference is missing",
        )
    for cmd in (profile, planning, guide, run, rewrite, audit, ranking, mix):
        cmd.add_argument("--out", "-o", type=Path, required=cmd in (run, rewrite))
        cmd.add_argument(
            "--force", action="store_true", help="Allow replacing regular output files only"
        )
    return cli


def _write(value, path, force):
    text = value if isinstance(value, str) else dumps(value)
    if path:
        write_file(path, text.encode("utf-8"), force=force)
    else:
        sys.stdout.write(text)


def _protect(args):
    inputs = [
        path
        for key in ("profile", "target", "contract", "candidate")
        if (path := getattr(args, key, None))
    ]
    inputs.extend(getattr(args, "references", []))
    inputs.extend(getattr(args, "candidates", []))
    if args.command == "compose":
        inputs.extend(parse_axes(args.take, "--take AXIS=PROFILE").values())
    for key in ("out", "report", "plan_out"):
        path = getattr(args, key, None)
        if path:
            ensure_destination(path, inputs, args.force)
            inputs.append(path)


def _export(parent: Path):
    source = Path(__file__).resolve().parents[1]
    dest = parent / "stylecast"
    if dest.exists() or dest.is_symlink() or source in dest.resolve().parents:
        raise StyleError(
            "Choose a new folder outside the source Skill; existing Skills are never overwritten"
        )
    # Export implementation and known resources only. Working profiles in the
    # local folder must never be bundled with a mountable Skill.
    paths = [
        source / name
        for name in (
            "SKILL.md",
            "__init__.py",
            "__main__.py",
            "agents/openai.yaml",
            "references/commands.md",
            "references/playbook.md",
            "references/LICENSE.txt",
        )
    ]
    paths.extend(p for p in (source / "scripts").rglob("*.py") if "__pycache__" not in p.parts)
    if any(not p.is_file() or p.is_symlink() or source not in p.resolve().parents for p in paths):
        raise StyleError("Skill installation is incomplete or contains an unsafe link")
    dest.mkdir(parents=True)
    for src in paths:
        write_file(dest / src.relative_to(source), src.read_bytes())
    return {"skill": str(dest), "files": len(paths)}


def dispatch(args) -> int:
    command = args.command
    if command == "export-skill":
        _write(_export(args.parent), None, False)
        return 0
    if command == "domains":
        adapters = [a for a in available() if not args.domain or a.domain == args.domain]
        if not adapters:
            raise StyleError("Unknown domain. Run domains without a filter")
        if args.json:
            _write(
                [
                    {
                        "domain": a.domain,
                        "format": a.format,
                        "extensions": a.extensions,
                        "features": {k: asdict(f) for k, f in a.features.items()},
                    }
                    for a in adapters
                ],
                None,
                False,
            )
        else:
            for a in adapters:
                axes = ", ".join(sorted({f.axis for f in a.features.values()}))
                print(f"{a.domain:10} {a.format:16} {', '.join(a.extensions):24} {axes}")
        return 0
    _protect(args)
    if command == "learn":
        result = learn(args.references, domain=args.domain)
    elif command == "compose":
        sources = parse_axes(args.take, "--take AXIS=PROFILE")
        result = compose(load_record(args.profile), {k: load_record(v) for k, v in sources.items()})
    elif command == "plan":
        result = plan(
            load_record(args.profile),
            args.target,
            strength=args.strength,
            axes=parse_axes(args.axis),
            features=parse_axes(args.feature, "--feature NAME=LEVEL"),
        )
    elif command == "brief":
        result = brief(load_record(args.contract))
    else:
        if command == "transfer":
            contract = _transfer_plan(
                args.references,
                args.target,
                domain=args.domain,
                strength=args.strength,
                axes=parse_axes(args.axis),
                features=parse_axes(args.feature, "--feature NAME=LEVEL"),
            )
            if args.plan_out:
                _write(contract, args.plan_out, args.force)
        else:
            contract = load_record(args.contract)
        flags = dict(
            references=args.references,
            required=args.required,
            forbidden=args.forbidden,
            min_score=args.min_score,
            keep_numbers=args.keep_numbers,
        )
        if command == "rank":
            result = rank(
                contract,
                args.candidates,
                target=args.target,
                require_invariant=args.require_invariant,
                **flags,
            )
        elif command == "check":
            result = check(
                contract,
                args.candidate,
                target=args.target,
                require_invariant=args.require_invariant,
                require_references=args.require_references,
                **flags,
            )
        else:
            result = apply(
                contract,
                args.target,
                args.out,
                force=args.force,
                require_references=args.require_references,
                **flags,
            )
            _write(result, args.report, args.force)
            return 0 if result["passed"] else 1
    _write(result, args.out, args.force)
    return 1 if isinstance(result, dict) and result.get("passed") is False else 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not os.environ.get("PYTHONIOENCODING"):
            stream.reconfigure(encoding="utf-8")
    try:
        return dispatch(parser().parse_args(argv))
    except (ValueError, OSError, RecursionError) as exc:
        print(f"stylecast: {exc}", file=sys.stderr)
        return 2
