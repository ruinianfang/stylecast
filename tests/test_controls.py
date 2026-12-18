"""Controls should change exactly what was requested, including single-feature overrides."""

import copy
import json

import pytest
from conftest import pair
from test_cli import run, validate

import stylecast as sw


def test_cli_change_one_feature_and_nothing_else(tmp_path, ui):
    ref, draft = ui
    out = tmp_path / "bigger.html"
    plan = tmp_path / "plan.json"
    report = json.loads(
        run(
            tmp_path,
            "transfer",
            draft,
            "-r",
            ref,
            "-s",
            "off",
            "-f",
            "heading_size=strict",
            "-o",
            out,
            "--plan-out",
            plan,
        )
    )
    assert report["passed"] and report["style"]["met"] == report["style"]["total"]
    assert out.read_bytes() == draft.read_bytes().replace(b"font-size: 32px", b"font-size: 48px")
    spec = json.loads(plan.read_bytes())
    validate(spec)
    assert spec["features"] == {"heading_size": 100}
    assert spec["rules"]["body_size"]["action"] == "keep"
    assert spec["rules"]["heading_size"]["action"] == "match"
    checked = sw.check(spec, ref, target=draft, references=ref)
    assert "body_size" in checked["changed_locked_features"]


def test_feature_beats_axis_and_axis_beats_global(tmp_path, ui):
    ref, draft = ui
    opts = {
        "strength": "close",
        "axes": {"typography": 0},
        "features": {"heading_size": 50, "accent": 0},
    }
    plan = sw.plan(sw.learn(ref), draft, **opts)
    assert plan["rules"]["heading_size"]["goal"] == 40
    assert plan["rules"]["body_size"]["level"] == 0
    assert plan["rules"]["page_bg"]["level"] == 80
    assert plan["rules"]["accent"]["level"] == 0
    out = tmp_path / "page.html"
    report = sw.transfer(ref, draft, out, **opts)
    assert report["passed"] and not report["changed_locked_features"]
    values = sw.learn(out)["signals"]
    assert values["accent"]["value"] == "#224bca"
    assert values["heading_size"]["value"] == 40
    assert values["font"]["value"] == "Arial"


def test_unobserved_explicit_feature_and_invalid_overrides(tmp_path, ui):
    ref, draft = ui
    profile = sw.learn(ref)
    for bad in ({"missing": 25}, {"heading_size": 120}, {"font": True}, ["accent=0"]):
        with pytest.raises(sw.StyleError):
            sw.plan(profile, draft, features=bad)
    with pytest.raises(sw.StyleError, match="No reference measurement"):
        sw.plan(profile, draft, features={"heading_ink": 100})
    report = run(
        tmp_path,
        "transfer",
        draft,
        "-r",
        ref,
        "-o",
        tmp_path / "out.html",
        "-f",
        "font=0",
        "--feature",
        "font=12",
        code=2,
    )
    assert "once per feature" in report
    spec = sw.plan(profile, draft, features={"heading_size": 25})
    for field in ({"heading_size": 83}, {"nonsense": 0}, {"heading_size": False}, None):
        altered = copy.deepcopy(spec)
        altered["features"] = field
        with pytest.raises(sw.StyleError):
            sw.validate_plan(altered)


def test_activation_points_still_apply(tmp_path, ui):
    ref, draft = ui
    profile = tmp_path / "profile.json"
    run(tmp_path, "learn", ref, "-o", profile)
    plan = json.loads(
        run(
            tmp_path,
            "plan",
            profile,
            "-t",
            draft,
            "-s",
            "0",
            "-f",
            "heading_size=5",
            "-f",
            "accent=100",
        )
    )
    assert "heading_size" in plan["inactive"] and "heading_size" not in plan["rules"]
    assert plan["rules"]["accent"]["action"] == "match"
    sw.validate_plan(plan)
    plan["features"]["heading_size"] = 99
    with pytest.raises(sw.StyleError):
        sw.validate_plan(plan)


def test_just_a_word_title_never_alters_body_or_margin(tmp_path):
    from docx import Document

    ref, draft = pair("docx")
    out = tmp_path / "title.docx"
    report = sw.transfer(ref, draft, out, strength=0, features={"title_size": 100})
    assert report["passed"] and report["invariant_equal"] and report["changed"]
    before, after = Document(draft), Document(out)
    assert after.paragraphs[0].runs[0].font.size.pt == 28
    assert after.sections[0].left_margin == before.sections[0].left_margin

    def everything_else(doc):
        return [p._p.xml for p in doc.paragraphs[1:]]

    assert everything_else(before) == everything_else(after)
