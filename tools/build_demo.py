"""Compile real offline transfers into a static, dependency-free comparison page."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stylecast as sw  # noqa: E402
from examples.run import voice_examples  # noqa: E402

CASES = {
    "ui": "ui/draft.html",
    "writing": "writing/draft.txt",
    "chart": "chart/draft.vl.json",
    "code": "code/draft.py",
    "document": "document/draft.md",
    "slides": "slides/draft.slides.md",
    "workflow": "workflow/draft.workflow.md",
}
DETAILS = {
    "ui": ("accent", "page_bg", "font", "heading_size", "gap", "radius"),
    "writing": ("voice", "opening", "sentence_units", "sentences_per_paragraph", "paragraphs"),
    "chart": ("mark_color", "axis_size", "title_size", "grid", "view_width", "view_height"),
    "code": ("quote", "indent", "function_case", "line_width"),
    "document": ("bullet", "delimiter", "checked_case", "heading_depth"),
    "slides": ("bullet", "slides", "title_level", "bullets_per_slide"),
    "workflow": ("bullet", "checked_case", "steps", "stages"),
}


def generate_case(work: Path, name: str, rel: str):
    draft = ROOT / "examples" / rel
    reference = draft.with_name(draft.name.replace("draft", "reference", 1))
    profile = sw.learn(reference)
    if profile["domain"] != name:
        raise RuntimeError(f"Incorrect domain detection for {rel}")
    files = {}

    def state(path, report):
        if not report["passed"] or report["guard"]["overlap"] != "clear":
            raise RuntimeError(f"Rejected state for {rel}: {report}")
        style = report["style"]
        observed = sw.learn(path)["signals"]
        raw = path.read_text("utf-8")
        if name == "chart":
            raw = json.dumps(json.loads(raw), ensure_ascii=False, separators=(",", ":"))
        return [
            files.setdefault(raw, len(files)),
            style["met"],
            style["total"],
            style["score"],
            list(report.get("agent_review", [])),
            [observed[k]["value"] for k in DETAILS[name]],
        ]

    data = {
        "file": rel,
        "ref": reference.read_text("utf-8"),
        "keys": DETAILS[name],
        "original": draft.read_text("utf-8"),
    }
    for mode in ("full", "palette") if name == "ui" else ("full",):
        series = []
        for level in range(101):
            output = work / draft.name
            kwargs = (
                {"strength": level}
                if mode == "full"
                else {"strength": 0, "axes": {"palette": level}}
            )
            contract = sw.plan(profile, draft, **kwargs)
            result = sw.apply(
                contract, draft, output, references=reference, require_references=True, force=True
            )
            if result["invariant_equal"] is not True:
                raise RuntimeError(f"Target changed at {level} for {rel}")
            series.append(state(output, result))
        data[mode] = series
    if name == "writing":
        data["agent"] = {}
        strict = sw.plan(profile, draft, strength=100)
        examples = [(0, draft, None, sw.check(strict, draft, references=reference, target=draft))]
        for level, path, _, report in [*examples, *voice_examples()]:
            report["agent_review"] = [
                k for k, r in report["style"]["features"].items() if r["status"] != "ok"
            ]
            data["agent"][level] = state(path, report)
        agent = draft.with_name("agent.txt")
        plan = sw.plan(profile, draft, strength=80)
        ranked = sw.rank(plan, [reference, draft, agent], references=reference, target=draft)
        if ranked["selected"] != 3:
            raise RuntimeError("Reference-copy check failed")
    data["files"] = list(files)
    return data


def build() -> str:
    template = Path(__file__).with_name("demo.template.html").read_text("utf-8")
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work:
        data = {k: generate_case(Path(work), k, v) for k, v in CASES.items()}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__PAYLOAD__", payload).replace("__VERSION__", sw.__version__)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Fail if the checked-in demo is stale")
    args = parser.parse_args()
    path = ROOT / "demo" / "index.html"
    content = build().encode("utf-8")
    if args.check:
        if path.read_bytes() != content:
            raise SystemExit("Demo is stale. Run python tools/build_demo.py")
    else:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
    print(
        f"Verified {len(CASES)} domains, 808 offline transfers and four agent rewrites ({len(content)} bytes)"
    )
