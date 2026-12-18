"""Black-box command tests in a directory outside the checkout."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import jsonschema
import pytest
from conftest import CASES, EXAMPLES, ROOT, pair

import stylecast as sw

RUN = ROOT / "stylecast/scripts/run.py"


def run(tmp_path, *args, code=0, runner=RUN, disable_site=True):
    flags = ["-I", "-S"] if disable_site else ["-I"]
    env = {**os.environ, "PYTHONUTF8": "1"}
    result = subprocess.run(
        [sys.executable, *flags, str(runner), *map(str, args)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=25,
        check=False,
    )
    assert result.returncode == code, (result.stderr, result.stdout)
    assert "Traceback" not in result.stderr
    return result.stdout if code != 2 else result.stderr


def validate(record):
    name = record["schema"].split("/")[-1].split("@")[0]
    schema = json.loads((ROOT / "schemas" / f"{name}.schema.json").read_bytes())
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(record)


def test_rank_malformed_candidate_does_not_hide_valid_ones(tmp_path):
    ref, draft = pair("python")
    bad = tmp_path / "broken.py"
    bad.write_text("def broken(!: pass")
    p = sw.plan(sw.learn(ref), draft)
    report = sw.rank(p, [bad, draft], references=ref, target=draft)
    validate(report)
    assert report["selected"] == 2
    assert report["candidates"][-1] == {
        "candidate": 1,
        "passed": False,
        "error": "invalid_artifact",
    }
    assert sw.rank(p, [bad], references=ref, target=draft)["selected"] is None


def test_cli_roundtrip_and_schema(tmp_path, ui):
    ref, target = ui
    profile = tmp_path / "多种 样式.json"
    plan = tmp_path / "plan.json"
    out = tmp_path / "finished.html"
    run(tmp_path, "learn", ref, "-o", profile)
    run(tmp_path, "plan", profile, "-t", target, "-s", "88", "-a", "layout=off", "-o", plan)
    for p in (profile, plan):
        validate(json.loads(p.read_bytes()))
    guide = run(tmp_path, "brief", plan)
    assert "palette" in guide and "keep 0" in guide and "Herbarium" not in guide
    report = json.loads(run(tmp_path, "apply", plan, target, "-r", ref, "-o", out))
    validate(report)
    assert report["written"] and report["invariant_equal"]
    checked = json.loads(
        run(
            tmp_path,
            "check",
            plan,
            out,
            "-r",
            ref,
            "-t",
            target,
            "--require",
            "Harbor Seat",
            "--require-invariant",
            "--require-references",
        )
    )
    validate(checked)
    assert checked["style"] == report["style"]
    rejected = json.loads(
        run(tmp_path, "check", plan, out, "-r", ref, "--forbid", "Harbor Seat", code=1)
    )
    assert not rejected["passed"]
    ranked = json.loads(
        run(tmp_path, "rank", plan, ref, out, "-t", target, "-r", ref, "--require-invariant")
    )
    validate(ranked)
    assert ranked["selected"] == 2


def test_compose_works_via_cli(tmp_path, ui):
    ref, draft = ui
    run(tmp_path, "learn", ref, "-o", "ref.json")
    run(tmp_path, "learn", draft, "-o", "draft.json")
    merged = json.loads(run(tmp_path, "compose", "ref.json", "--take", "palette=draft.json"))
    validate(merged)
    assert merged["signals"]["accent"]["value"] == "#224bca"
    assert merged["signals"]["heading_size"]["value"] == 48


def test_transfer_status_and_overwrite_protection(tmp_path, prose):
    ref, draft = prose
    out = tmp_path / "final.txt"
    args = ("transfer", draft, "-r", ref, "-s", "strict", "-o", out)
    run(tmp_path, *args, "--report", "audit.json", "--plan-out", "plan.json")
    assert json.loads((tmp_path / "audit.json").read_bytes())["written"] is True
    assert "already exists" in run(tmp_path, *args, code=2)
    run(tmp_path, *args, "--force")
    run(tmp_path, *args, "--plan-out", out, "--force", code=2)
    run(tmp_path, *args, "--report", draft, "--force", code=2)
    run(tmp_path, *args, "--report", ref, "--force", code=2)
    run(tmp_path, *args, "--axis", "tone=10", "--axis", "tone=12", "--force", code=2)
    run(tmp_path, *args, "--axis", "bad", "--force", code=2)
    other = tmp_path / "rejected.txt"
    rejected = json.loads(
        run(tmp_path, "transfer", draft, "-r", ref, "--min-score", "100", "-o", other, code=1)
    )
    assert not rejected["written"] and not other.exists()


def test_export_portable_isolation(tmp_path, ui):
    dest = tmp_path / "unrelated folder"
    src, target = ui
    run(tmp_path, "export-skill", dest)
    entry = dest / "stylecast/scripts/run.py"
    assert entry.exists() and (dest / "stylecast/SKILL.md").exists()
    assert (dest / "stylecast/references/LICENSE.txt").read_bytes() == (
        ROOT / "LICENSE"
    ).read_bytes()
    assert not list(dest.rglob("__pycache__"))
    version = run(tmp_path, "--version", runner=entry)
    assert sw.__version__ in version
    out = tmp_path / "new.html"
    report = json.loads(run(tmp_path, "transfer", target, "-r", src, "-o", out, runner=entry))
    assert report["passed"] and out.exists()
    assert "never overwritten" in run(tmp_path, "export-skill", dest, code=2)
    (dest / "stylecast/private-profile.json").write_text("{}")
    run(tmp_path, "export-skill", tmp_path / "second", runner=entry)
    assert not (tmp_path / "second/stylecast/private-profile.json").exists()


def test_domains_errors_and_optional_dependencies(tmp_path):
    assert len(json.loads(run(tmp_path, "domains", "--json"))) == len(sw.available())
    assert "markdown" in run(tmp_path, "domains", "-d", "document")
    assert "Unknown domain" in run(tmp_path, "domains", "-d", "imaginary", code=2)
    assert "lxml" in run(tmp_path, "learn", pair("docx")[0], code=2)
    assert "PyYAML" in run(tmp_path, "learn", EXAMPLES / "workflow/review.yaml", code=2)
    not_an_image = tmp_path / "fake.png"
    not_an_image.write_bytes(b"placeholder")
    assert "Pillow" in run(tmp_path, "learn", not_an_image, code=2)
    assert "local file" in run(tmp_path, "learn", "no-such-file.md", code=2)
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema":"stylecast/profile@0"}')
    assert "profile@1" in run(tmp_path, "plan", invalid, code=2)


def test_end_to_end_examples_without_site_packages(tmp_path):
    run(tmp_path, "--out", tmp_path / "demo", runner=EXAMPLES / "run.py")
    ranking = json.loads((tmp_path / "demo/writing/ranking.json").read_bytes())
    assert ranking["selected"] == 3
    validate(ranking)
    folder = tmp_path / "demo/writing"
    variants = json.loads((folder / "agent-levels.json").read_bytes())
    assert list(variants) == ["20", "55", "80", "100"]
    for entry in variants.values():
        assert (folder / entry["file"]).read_bytes() == (
            EXAMPLES / "writing" / entry["file"]
        ).read_bytes()
        for field in ("assigned", "fixed_strict"):
            validate(entry[field])
            assert entry[field]["passed"] and entry[field]["guard"]["overlap"] == "clear"
    assert (tmp_path / "demo/ui/result.html").exists()


def test_standalone_extension(tmp_path):
    folder = EXAMPLES / "extension"
    ref, target = folder / "reference.srt", folder / "draft.srt"
    out = tmp_path / "new.srt"
    report = json.loads(
        run(
            tmp_path,
            "transfer",
            target,
            "-r",
            ref,
            "-s",
            80,
            "-o",
            out,
            runner=folder / "subtitles.py",
        )
    )
    validate(report)
    assert report["invariant_equal"] and report["changed"]
    assert out.read_text().split() == target.read_text().split()
    assert "Clouds" not in out.read_text()


@pytest.mark.parametrize("name", CASES)
def test_schema_for_all_builtin_paths(tmp_path, name):
    ref, draft = pair(name)
    prof = sw.learn(ref)
    plan = sw.plan(prof, draft, strength=80)
    for obj in (
        prof,
        plan,
        sw.plan(prof),
        sw.plan(prof, draft, strength=0),
        sw.apply(plan, draft, tmp_path / draft.name, references=ref),
    ):
        validate(obj)


def test_unsafe_or_stale_contract_fails_before_writing(tmp_path, ui):
    ref, draft = ui
    p = sw.plan(sw.learn(ref), draft, strength=100)
    for update in (
        {"strength": "strict"},
        {"schema": "1"},
        {"extra": "payload"},
        {"inactive": ["exotic"]},
        {"axes": []},
        {"rules": {"bad": "unsupported"}},
    ):
        with pytest.raises(sw.StyleError):
            sw.validate_plan({**p, **update})
    for body in ("[]", '{"schema":true,"schema":false}', '{"bad":NaN}'):
        path = tmp_path / "malformed.json"
        path.write_text(body)
        run(tmp_path, "brief", path, code=2)


def test_hardlinked_inputs_cannot_be_outputs(tmp_path, ui):
    src = tmp_path / "source.html"
    src.write_bytes(ui[0].read_bytes())
    linked = tmp_path / "output.html"
    try:
        os.link(src, linked)
    except OSError:
        pytest.skip("No hard link support")
    with pytest.raises(sw.StyleError):
        sw.transfer(src, ui[1], linked, force=True)
    assert src.read_bytes() == ui[0].read_bytes()
