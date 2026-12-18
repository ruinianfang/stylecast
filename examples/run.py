"""Reproduce the shipped examples with just Python. Outputs go to a fresh directory."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import stylecast as sw  # noqa: E402

CASES = {
    "ui": "ui/draft.html",
    "writing": "writing/draft.txt",
    "document": "document/draft.md",
    "slides": "slides/draft.slides.md",
    "code": "code/draft.py",
    "chart": "chart/draft.vl.json",
    "workflow": "workflow/draft.workflow.md",
    "pipeline": "workflow/draft.workflow.json",
    "docx": "office/draft.docx",
    "pptx": "office/draft.pptx",
    "frontend": "frontend/draft.ts",
    "svg": "chart/draft.svg",
}


VOICE_FILES = {20: "agent-20.txt", 55: "agent-55.txt", 80: "agent.txt", 100: "agent-100.txt"}


def voice_examples():
    """Review fixed Agent examples against one reference and one unchanged fact inventory."""
    folder = HERE / "writing"
    ref = folder / "reference.txt"
    draft = folder / "draft.txt"
    profile = sw.learn(ref)
    common = sw.plan(profile, draft, strength="strict")
    required = [
        "社区旧书交换会",
        "周六下午两点",
        "河畔图书馆一层",
        "三本",
        "入口",
        "工作人员",
        "登记卡",
    ]
    for level, filename in VOICE_FILES.items():
        candidate = folder / filename
        checks = dict(
            target=draft,
            references=ref,
            require_references=True,
            required=required,
            forbidden=["北斗", "星图", "星星"],
        )
        assigned = sw.check(sw.plan(profile, draft, strength=level), candidate, **checks)
        strict = sw.check(common, candidate, **checks)
        if not (assigned["passed"] and strict["passed"]):
            raise sw.StyleError(f"Voice example failed at {level}")
        yield level, candidate, assigned, strict


def save(path: Path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(case, strength, parent):
    folder = parent / case
    folder.mkdir()
    draft = HERE / CASES[case]
    sample = draft.with_name(draft.name.replace("draft", "reference", 1))
    destination = folder / draft.name.replace("draft", "result", 1)
    profile = sw.learn(sample)
    plan = sw.plan(profile, draft, strength=strength)
    save(folder / "profile.json", profile)
    save(folder / "plan.json", plan)
    (folder / "guide.md").write_text(sw.brief(plan), encoding="utf-8")
    output = sw.apply(plan, draft, destination, references=sample, require_references=True)
    save(folder / "check.json", output)
    if not output["passed"]:
        raise sw.StyleError(f"Inspect checks in {folder}")
    metrics = output["style"]
    print(
        f"{case:10}  {metrics['met']:2}/{metrics['total']:<2} goals   overlap={output['guard']['overlap']:9}   {destination.name}"
    )
    if case == "writing":
        # The Agent-written example is an independent artifact. Its facts
        # must be checked separately from its sentence structure.
        agent = draft.with_name("agent.txt")
        items = [draft, destination, agent, sample]
        report = sw.rank(
            plan,
            items,
            references=sample,
            target=draft,
            required=["周六下午两点", "河畔图书馆一层", "三本", "登记卡"],
        )
        save(folder / "ranking.json", report)
        voices = {}
        for level, path, assigned, strict in voice_examples():
            (folder / path.name).write_bytes(path.read_bytes())
            voices[level] = {"file": path.name, "assigned": assigned, "fixed_strict": strict}
        save(folder / "agent-levels.json", voices)
        save(folder / "agent-check.json", sw.check(plan, agent, references=sample, target=draft))
        print(
            f"            Ranked draft, automatic pass, agent rewrite, original reference. Selected #{report['selected']}"
        )
        if report["selected"] == 4 or not report["passed"]:
            raise sw.StyleError("Expected a clean candidate")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--case", choices=CASES, action="append", help="Run selected cases only. Repeatable"
    )
    cli.add_argument("--office", action="store_true", help="Include DOCX and PPTX (requires lxml)")
    cli.add_argument(
        "--all",
        action="store_true",
        help="Include Office, SVG and TypeScript (requires all extras)",
    )
    cli.add_argument("--strength", "-s", default="close")
    cli.add_argument(
        "--out", type=Path, help="Fresh destination. Defaults to a unique folder in out/"
    )
    args = cli.parse_args()
    optional = {"frontend", "svg"}
    if not args.office:
        optional.update({"docx", "pptx"})
    paths = list(dict.fromkeys(args.case or [k for k in CASES if args.all or k not in optional]))
    if args.out:
        dest = args.out.resolve()
        dest.mkdir(parents=True, exist_ok=False)
    else:
        (ROOT / "out").mkdir(exist_ok=True)
        dest = Path(tempfile.mkdtemp(dir=ROOT / "out", prefix="examples-"))
    print(f"Strength {args.strength} | {dest}")
    for key in paths:
        run(key, args.strength, dest)


if __name__ == "__main__":
    try:
        main()
    except (sw.StyleError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
