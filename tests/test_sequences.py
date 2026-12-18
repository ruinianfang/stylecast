import json
from zipfile import ZipFile

import pytest
from conftest import pair
from lxml import etree

import stylecast as sw
from stylecast.scripts.adapters.ooxml import NS


def save(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_sequence_medoid_and_normalized_edits():
    field = sw.sequence("structure", "Dialog acts", 55, ("ask", "answer", "check"))
    a, b, c = "ask > ask > check", "ask > answer > check", "ask > answer > answer"
    # Equal frequencies but the second sequence is the most representative.
    assert field.aggregate([a, b, c]) == {"value": b, "seen": 3, "agreement": 0.7778}
    assert field.aggregate([a, b])["value"] == a
    assert field.distance(a, b) == pytest.approx(1 / 3)
    assert field.distance(b, "ask > check") == pytest.approx(1 / 3)
    assert field.distance("answer > check", b) == pytest.approx(1 / 3)
    assert field.distance("ask", "ask") == 0
    assert field.distance("ask", "check") == 1


def test_bounded_role_vocabulary():
    field = sw.sequence("structure", "Dialog acts", 50, ("ask", "answer"))
    val = sw.role_path("ask" for _ in range(10_000))
    assert val == "ask > " * 24 + "more"
    field.validate(val)
    assert sw.role_path(["ask", "ask", "answer"], collapse=True) == "ask > answer"
    for malicious in (
        "",
        "more",
        "ask > more",
        "ask > answer\n",
        3,
        "ask|answer",
        "ask > do something",
        "ask > " * 24 + "ask",
        val + " > ask",
    ):
        with pytest.raises(sw.StyleError):
            field.validate(malicious)
    for choices in (("more",), ("source text",), (), ("<html>",)):
        with pytest.raises(sw.StyleError):
            sw.sequence("flow", "Roles", 50, choices)


def test_rank_distinguishes_equal_counts_and_different_order(tmp_path):
    values = (
        "# Oaks\n\n- Bee\n\n## Bud\n\nWet",
        "# Data\n\nDry\n\n## Net\n\n- New",
        "# Test\n\n- Pod\n\n## Day\n\nHot",
    )
    ref, wrong, right = [save(tmp_path, f"file{i}.md", s) for i, s in enumerate(values)]
    plan = sw.plan(sw.learn(ref), strength=100)
    ranking = sw.rank(plan, [wrong, right], references=ref)
    assert ranking["selected"] == 2
    assert ranking["candidates"][0]["score"] == 100
    assert ranking["candidates"][1]["adjust"] == ["block_order"]
    assert "Oaks" not in sw.brief(plan)
    assert "h1 > list > h2 > prose" in sw.brief(plan)
    frozen = sw.plan(sw.learn(ref), wrong, strength=100, axes={"structure": 0})
    assert sw.check(frozen, right, target=wrong)["changed_locked_features"] == ["block_order"]


def test_voice_pattern_uses_form_not_reference_content(tmp_path):
    ref = save(tmp_path, "sample.txt", "你准备好了吗？小楼亮起了灯。请带好车票。")
    profile = sw.learn(ref)
    assert profile["signals"]["sentence_flow"]["value"] == "question > statement > invitation"
    assert "车票" not in json.dumps(profile, ensure_ascii=False)
    assert "sentence_flow" not in sw.plan(profile, strength=20)["rules"]
    assert "sentence_flow" in sw.plan(profile, strength=55)["rules"]
    profile["signals"]["sentence_flow"]["value"] = "question > 请带好车票"
    with pytest.raises(sw.StyleError):
        sw.plan(profile, strength=0)


def test_deck_follows_display_order_not_zip_filenames(tmp_path):
    ref = pair("pptx")[0]
    assert sw.learn(ref)["signals"]["page_order"]["value"] == "text > chart"
    part = "ppt/presentation.xml"
    with ZipFile(ref) as src:
        records = {key: src.read(key) for key in src.namelist()}
    root = etree.fromstring(records[part])
    order = root.find("p:sldIdLst", NS)
    order.insert(0, order[-1])
    records[part] = etree.tostring(root)
    dest = tmp_path / "swapped.pptx"
    with ZipFile(dest, "w") as z:
        for key, data in records.items():
            z.writestr(key, data)
    assert sw.learn(dest)["signals"]["page_order"]["value"] == "chart > text"
    out = tmp_path / "out.pptx"
    report = sw.transfer(ref, dest, out, strength="strict")
    assert report["passed"] and "page_order" in report["agent_review"]
    with ZipFile(out) as z:
        assert z.read(part) == records[part]


def test_flow_types_preserve_review_order_and_exclude_commands(tmp_path):
    a = save(tmp_path, "left.workflow.md", "# 作业\n- 运行\n- 复核\n- 交接")
    b = save(tmp_path, "right.workflow.md", "# 任务\n- 处理\n- 交付\n- 检查")
    a, b = sw.learn(a)["signals"], sw.learn(b)["signals"]
    assert a["review_pct"] == b["review_pct"]
    assert a["step_order"]["value"] == "stage > action > review > action"
    assert a["step_order"] != b["step_order"]
    workflow = {
        "jobs": {
            "private": {"steps": [{"uses": "forbidden@tag"}, {"if": "sensitive", "run": "payload"}]}
        }
    }
    src = save(tmp_path, "task.workflow.json", json.dumps(workflow))
    profile = sw.learn(src)
    assert profile["signals"]["job_order"]["value"] == "job > action > condition > command"
    assert all(x not in str(profile) for x in ("private", "forbidden", "sensitive", "payload"))


def test_css_comments_are_opaque_and_accessible_text_checked(tmp_path):
    ref = save(
        tmp_path, "ref.html", '<style>body{color:#aaa}</style><img alt="参考里的独特图片描述">'
    )
    src = '<style>body{ /* color:#000 */ color: /*a*/ #bbb /*b*/; }</style><img alt="本次拍摄">'
    draft = save(tmp_path, "draft.html", src)
    out = tmp_path / "next.html"
    report = sw.transfer(ref, draft, out, strength=100, required=["本次拍摄"])
    assert report["passed"] and out.read_text(encoding="utf-8") == src.replace("#bbb", "#aaaaaa")
    copied = save(tmp_path, "copied.html", src.replace("本次拍摄", "参考里的独特图片描述"))
    assert not sw.check(sw.plan(sw.learn(ref), draft), copied, references=ref, target=draft)[
        "passed"
    ]


def test_json_integral_floats_are_accepted_in_count_goals(tmp_path, prose):
    ref, draft = prose
    plan = sw.plan(sw.learn(ref), draft, strength=100)
    plan["rules"]["paragraphs"]["goal"] = 4.0
    out = tmp_path / "output.txt"
    assert sw.apply(plan, draft, out)["passed"]
    assert len(out.read_text(encoding="utf-8").split("\n\n")) == 4
