import json

import pytest
from conftest import pair

import stylecast as sw


@pytest.mark.parametrize(
    ("snippet", "source", "candidate"),
    [
        (
            "星港夜航计划",
            "观星记录。\n星港夜航计划\n周日复查。",
            "集合地点。\n星港夜航计划\n请自带雨伞。",
        ),
        (
            "Keep the compass steady",
            "Go outside. Keep the compass steady. Find the next marker.",
            "Use this plan. Keep the compass steady. End here.",
        ),
        ("四季", "四季", "四季"),
    ],
)
def test_short_sentences_and_existing_phrases(snippet, source, candidate):
    copied = sw.review_text(candidate, [source])
    assert not copied["passed"] and copied["matches"][0]["short_exact"]
    existing = sw.review_text(candidate, [source], target=candidate)
    assert existing["passed"]
    assert snippet not in json.dumps(copied, ensure_ascii=False)


@pytest.mark.parametrize(
    ("source", "draft", "ok"),
    [
        ("样本 120，比例 8.5%。", "比例 ８.５ %，共 120 个样本。", True),
        ("比例 42%，比例 42%。", "比例 42%。", False),
        ("增长 20%", "增长 20", False),
        ("−15.3 °C", "-15.3 °C", True),
        ("温度 13，数量 27", "温度 13，数量 28", False),
        ("weight 14kg", "weight 17kg", False),
        ("p = 2e-4", "p = 2e-5", False),
    ],
)
def test_number_gate(source, draft, ok):
    result = sw.review_text(draft, [], target=source, keep_numbers=True)
    assert result["numbers_equal"] is ok
    assert result["passed"] is ok
    assert sw.review_text(draft, [], target=source)["passed"]


def test_keep_numbers_requires_baseline():
    with pytest.raises(sw.StyleError, match="original target"):
        sw.review_text("10", ["20"], keep_numbers=True)


def test_candidate_with_changed_value_rejected(tmp_path):
    ref = pair("prose")[0]
    base = tmp_path / "draft.txt"
    wrong = tmp_path / "wrong.txt"
    base.write_text("共有 30 位访客。参与率为 70%。", encoding="utf-8")
    wrong.write_text("你猜来了多少位访客？共有 30 位，参与率为 90%。", encoding="utf-8")
    plan = sw.plan(sw.learn(ref), base)
    result = sw.rank(plan, [wrong, base], references=ref, target=base, keep_numbers=True)
    assert result["selected"] == 2
    assert result["candidates"][-1]["guard"]["numbers_equal"] is False


def test_exact_source_copy_without_original_file_at_check_time(prose):
    ref, draft = prose
    plan = sw.plan(sw.learn(ref), draft)
    report = sw.check(plan, ref)
    assert report["guard"]["reference_file_match"]
    assert report["guard"]["overlap"] == "unchecked"
    assert not report["passed"]
    same = sw.check(sw.plan(sw.learn(ref), ref), ref, target=ref, references=ref)
    assert same["passed"]


def test_same_css_presentation_is_allowed_if_content_is_preserved(tmp_path):
    ref, draft, out = [tmp_path / (name + ".css") for name in ("ref", "draft", "out")]
    ref.write_text("body { color: #123456 }")
    draft.write_text("body { color: #234567 }")
    result = sw.transfer(ref, draft, out, strength=100, require_references=True)
    assert result["passed"] and result["guard"]["reference_file_match"]
    assert result["guard"]["overlap"] == "unchecked"
    assert out.read_bytes() == ref.read_bytes()


def test_ordinal_counts_visual_reference(tmp_path, ui):
    from PIL import Image

    bg = tmp_path / "image.png"
    Image.new("RGB", (30, 30), "red").save(bg)
    ref, draft = ui
    contract = sw.plan(sw.learn(ref), draft)
    report = sw.check(contract, ref, references=[bg, ref], target=draft)
    assert report["guard"]["matches"][0]["reference"] == 2
    assert report["guard"]["image_references_without_ocr"] == 1
