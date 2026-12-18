import json

import pytest

from stylecast import StyleError, review_text
from stylecast.scripts.guard import MAX_VISIBLE


@pytest.mark.parametrize(
    "original,quoted",
    [
        (
            "参考里有一句很容易被拿来照搬的独特描述。",
            "另一个开头。参考里有一句，很容易被拿来照搬的独特描述！",
        ),
        (
            "The archive catalog uses an unusual violet ribbon every winter.",
            "The archive catalog uses an UNUSUAL violet-ribbon every winter!",
        ),
        ("SAMPLE", "ｓａｍｐｌｅ"),
        ("We can be reached via a@example.com", "Write to a@example.com"),
        ("A link https://x.org", "Open https://x.org."),
        ("落日之前再去看看", "落日之前再去看看！"),
    ],
)
def test_incoming_overlap(original, quoted):
    report = review_text(quoted, [original], target="unrelated")
    assert not report["passed"] and report["overlap"] == "review"
    assert report["matches"][0]["reference"] == 1
    assert original not in json.dumps(report, ensure_ascii=False)


def test_existing_target_overlap_is_exempt():
    shared = "This common project description already exists in the user's source."
    report = review_text(shared + " New material.", [shared], target=shared)
    assert report["passed"] and report["overlap"] == "clear"


def test_number_coincidence_and_exact_literals():
    report = review_text(
        "面积 31.5 公顷",
        ["成本 31.5 元"],
        target="面积",
        required=["面积", "31.5", "ABC"],
        forbidden=["ABC", "公顷"],
    )
    assert report["shared_new_numbers"] == 1
    assert report["missing_required"] == [3] and report["found_forbidden"] == [2]
    assert report["overlap"] == "clear" and not report["passed"]


def test_empty_or_oversize_checks():
    with pytest.raises(StyleError):
        review_text("test", "sample")
    with pytest.raises(StyleError):
        review_text("test", [], required=[""])
    with pytest.raises(StyleError):
        review_text("a" * (MAX_VISIBLE + 1), ["sample"])
    assert review_text("target", [])["overlap"] == "unchecked"
