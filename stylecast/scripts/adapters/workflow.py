"""Analyze process patterns. Never execute, import or synthesize workflow commands."""

from __future__ import annotations

import json
import re
from collections import Counter
from statistics import median

from ..io import parse_json
from ..model import Adapter, Observation, Source, StyleError, choice, metric, sequence
from ..patterns import role_path
from .chart import leaves
from .markdown import LIST_FEATURES, Markdown, scan
from .writing import lexemes, percent


class Checklist(Markdown):
    domain, format, extensions = "workflow", "checklist", (".md", ".markdown")
    features = {
        **LIST_FEATURES,
        "step_order": sequence(
            "process", "Action and review order by stage", 55, ("stage", "action", "review")
        ),
        "steps": metric("process", "Action count", 45, 8, high=10000),
        "step_units": metric("density", "Median action length", 1, 20, high=10000),
        "task_pct": metric("process", "Steps with explicit checkboxes (%)", 20, 50),
        "stages": metric("structure", "Named stages", 50, 5, high=10000),
        "review_pct": metric("process", "Verification or review steps (%)", 25, 35),
        "order_pct": metric("structure", "Explicitly numbered steps (%)", 40, 60),
    }

    def observe(self, source: Source) -> Observation:
        base = super().observe(source)
        rows = list(scan(source.text))
        steps = [(k, m[4]) for k, _, _, m in rows if k in {"ordered", "task", "bullet"}]
        if not steps:
            raise StyleError("Expected a Markdown list or task checklist")
        values = {k: v for k, v in base.values.items() if k in LIST_FEATURES}
        review = re.compile(
            r"(?i)\b(?:verify|check|approve|review|test|validate|inspect)\b|检查|复核|验证|验收|确认|审批|审核|测试"
        )
        values.update(
            step_order=role_path(
                "stage" if k == "heading" else "review" if review.search(m[4]) else "action"
                for k, _, _, m in rows
                if k in {"heading", "ordered", "task", "bullet"}
            ),
            steps=min(10000, len(steps)),
            step_units=min(10000, round(median(lexemes(text) for _, text in steps))),
            task_pct=percent(sum(k == "task" for k, _ in steps), len(steps)),
            stages=min(10000, sum(k == "heading" for k, *_ in rows)),
            review_pct=percent(sum(bool(review.search(s)) for _, s in steps), len(steps)),
            order_pct=percent(sum(k == "ordered" for k, _ in steps), len(steps)),
        )
        return Observation(values, base.visible, base.invariant)


def load_yaml(text: str):
    try:
        import yaml
    except ImportError as exc:
        raise StyleError("YAML needs the optional dependency: pip install PyYAML") from exc

    class Loader(yaml.SafeLoader):
        # Keep keys such as 'on' as strings. Parse YAML booleans only as true/false.
        yaml_implicit_resolvers = {
            k: [(tag, regex) for tag, regex in rows if not tag.endswith((":bool", ":timestamp"))]
            for k, rows in yaml.SafeLoader.yaml_implicit_resolvers.items()
        }

        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep)
            if len(mapping) != len(node.value) or not all(isinstance(k, str) for k in mapping):
                raise StyleError("YAML workflow keys must be unique strings")
            return mapping

    Loader.add_implicit_resolver(
        "tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$", re.I), list("tTfF")
    )
    try:
        for token in yaml.scan(text):
            if isinstance(
                token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)
            ):
                raise StyleError("Use plain YAML without tags, aliases or anchors")
        return yaml.load(text, Loader=Loader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise StyleError("Invalid or unsupported YAML workflow") from exc


def parse_pipeline(source: Source) -> dict:
    spec = parse_json(source.text) if source.suffix == ".json" else load_yaml(source.text)
    if not isinstance(spec, dict) or not isinstance(spec.get("jobs"), dict) or not spec["jobs"]:
        raise StyleError("Expected a non-empty jobs mapping in a GitHub Actions-style workflow")
    for job in spec["jobs"].values():
        if not isinstance(job, dict) or not isinstance(job.get("steps", []), list):
            raise StyleError("Each job must be an object with an optional steps list")
        if not all(isinstance(s, dict) for s in job.get("steps", [])):
            raise StyleError("Each workflow step must be an object")
    return spec


def indent(text: str):
    levels = [m[1] for m in re.finditer(r"(?m)^([ \t]+)\S", text)]
    if not levels:
        return "compact"
    first = min(levels, key=len)
    return {"  ": "spaces_2", "    ": "spaces_4", "\t": "tab"}.get(first, "other")


def job_roles(jobs):
    # Declaration order only. Dependencies, not appearance, govern execution.
    for job in jobs:
        yield "dependent" if "needs" in job else "job"
        if "uses" in job:
            yield "reuse"
        for step in job.get("steps", []):
            if "if" in step:
                yield "condition"
            yield "action" if "uses" in step else "command" if "run" in step else "other"


class Pipeline(Adapter):
    domain, format, extensions = "workflow", "pipeline", (".json", ".yml", ".yaml")
    features = {
        "step_count": metric("process", "Median steps per job", 1, 6, high=10000),
        "named_pct": metric("conventions", "Steps with human-readable names (%)", 15, 60),
        "indent": choice(
            "layout",
            "Serialization indentation (JSON only for auto)",
            20,
            ("compact", "spaces_2", "spaces_4", "tab", "other"),
            auto=True,
        ),
        "job_order": sequence(
            "structure",
            "Declared jobs and steps (not runtime order)",
            65,
            ("job", "dependent", "reuse", "condition", "action", "command", "other"),
        ),
        "job_count": metric("structure", "Jobs", 50, 5, low=1, high=10000),
        "dependent_pct": metric("structure", "Jobs with explicit dependencies (%)", 45, 50),
        "conditional_pct": metric("process", "Steps with explicit conditions (%)", 30, 40),
        "timeout_pct": metric("process", "Jobs with an explicit time budget (%)", 55, 50),
        "id_case": choice(
            "conventions",
            "Dominant job identifier separator",
            60,
            ("hyphen", "underscore", "simple"),
        ),
    }

    def observe(self, source: Source) -> Observation:
        spec = parse_pipeline(source)
        jobs = list(spec["jobs"].values())
        steps = [step for job in jobs for step in job.get("steps", [])]
        values = {
            "job_order": role_path(job_roles(jobs)),
            "job_count": min(10000, len(jobs)),
            "step_count": min(10000, round(median(len(j.get("steps", [])) for j in jobs))),
            "named_pct": percent(sum("name" in s for s in steps), len(steps)),
            "conditional_pct": percent(sum("if" in s for s in steps), len(steps)),
            "dependent_pct": percent(sum("needs" in j for j in jobs), len(jobs)),
            "timeout_pct": percent(sum("timeout-minutes" in j for j in jobs), len(jobs)),
            "id_case": Counter(
                "hyphen" if "-" in k else "underscore" if "_" in k else "simple"
                for k in spec["jobs"]
            ).most_common(1)[0][0],
            "indent": indent(source.text),
        }
        notes = (
            ()
            if source.suffix == ".json"
            else (
                "YAML is analysis-only to preserve comments, quoting, multiline scripts and triggers.",
            )
        )
        return Observation(
            values,
            "\n".join(leaves(spec)),
            json.dumps(spec, ensure_ascii=False, allow_nan=False),
            notes,
        )

    def rewrite(self, source: Source, goals: dict) -> bytes:
        width = goals.get("indent")
        if source.suffix != ".json" or width in (None, "other"):
            return source.data
        spec = parse_pipeline(source)
        indentation = {"compact": None, "spaces_2": 2, "spaces_4": 4, "tab": "\t"}[width]
        return source.encode(
            json.dumps(spec, ensure_ascii=False, indent=indentation, allow_nan=False) + "\n"
        )
