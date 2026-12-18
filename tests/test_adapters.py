import ast
import json
import re
from pathlib import Path

import pytest
import yaml
from conftest import EXAMPLES, pair

import stylecast as sw


def make(tmp_path: Path, name: str, data: str):
    path = tmp_path / name
    path.write_bytes(data.encode("utf-8"))
    return path


def test_wording_requires_agent_and_paragraphs_preserve_content(tmp_path, prose):
    ref, draft = prose
    dest = tmp_path / "candidate.txt"
    report = sw.transfer(ref, draft, dest, strength="strict")
    original = draft.read_text("utf-8")
    finished = dest.read_text("utf-8")
    assert re.sub(r"\s", "", finished) == re.sub(r"\s", "", original)
    assert len(finished.split("\n\n")) == 4
    assert report["style"]["score"] != 100 and "voice" in report["agent_review"]
    assert "你" not in finished


@pytest.mark.parametrize(("level", "count"), [(20, 1), (55, 2), (80, 3), (100, 4)])
def test_reflow_coordinates_structure_and_rhythm(tmp_path, prose, level, count):
    ref, target = prose
    out = tmp_path / "prose.txt"
    report = sw.transfer(ref, target, out, strength=level)
    assert report["invariant_equal"]
    assert len(out.read_text("utf-8").split("\n\n")) == count
    assert "paragraphs" not in report["agent_review"]
    assert "sentences_per_paragraph" not in report["agent_review"]
    for axis in ("structure", "rhythm"):
        locked = tmp_path / (axis + ".txt")
        report = sw.transfer(ref, target, locked, strength=level, axes={axis: 0})
        assert report["passed"] and locked.read_bytes() == target.read_bytes()


def test_english_boundaries_and_bom(tmp_path):
    ref = make(tmp_path, "r.txt", "Try again.\n\nGet up.\n\nGo home.\n")
    draft = make(
        tmp_path, "d.txt", "\ufeffDr. Chen got up. She paid 3.50 dollars. Then she left!\r\n"
    )
    out = tmp_path / "new.txt"
    assert sw.transfer(ref, draft, out, strength=100)["passed"]
    assert (
        out.read_bytes()
        == "\ufeffDr. Chen got up.\r\n\r\nShe paid 3.50 dollars.\r\n\r\nThen she left!\r\n".encode()
    )


def test_structured_prose_skips_reflow(tmp_path, prose):
    draft = make(tmp_path, "d.txt", "# Heading\n\nOne. Two. Three.\n\n- Four.\n")
    out = tmp_path / "out.txt"
    report = sw.transfer(prose[0], draft, out, strength=100)
    assert not report["changed"] and report["notes"]
    assert out.read_bytes() == draft.read_bytes()


def test_fences_frontmatter_rules_and_task_state(tmp_path):
    ref = pair("markdown")[0]
    data = """---
title: Private
- untouched configuration
---
# Heading

- [x] already done
- [ ] keep open

````md
- inside code
```
- still code
````

1. new item
- - -
<div>
- literal
</div>
"""
    draft = make(tmp_path, "d.md", data)
    out = tmp_path / "new.md"
    report = sw.transfer(ref, draft, out, strength=100)
    assert report["passed"]
    assert out.read_text() == data.replace("- [x]", "* [X]").replace("- [ ]", "* [ ]").replace(
        "1. new", "1) new"
    )
    assert "Private" not in str(sw.learn(draft))


def test_slide_markdown_skips_rule_in_code_and_header(tmp_path):
    draft = make(
        tmp_path, "d.slides.md", "---\nmarp: true\n---\n# One\n~~~\n---\n~~~\n---\n# Two\n"
    )
    profile = sw.learn(draft)
    assert profile["signals"]["slides"]["value"] == 2
    assert sw.learn(draft, domain="document")["format"] == "markdown"


def test_python_preserves_values_comments_and_multiline(tmp_path):
    code = "def name(x):\r\n    # say hello\r\n    content = '''long\r\n    keep indent\r\n    '''\r\n    if x:\r\n        return \"hello\"\r\n    return \"isn't\" + content\r\n"
    draft = make(tmp_path, "d.py", code)
    out = tmp_path / "out.py"
    report = sw.transfer(pair("python")[0], draft, out, strength=100)
    assert report["passed"]
    updated = out.read_bytes().decode()
    assert "  # say hello\r\n" in updated
    assert "    keep indent\r\n" in updated
    assert "    return 'hello'" in updated and '"isn\'t"' in updated
    assert ast.dump(ast.parse(code)) == ast.dump(ast.parse(updated))


def test_untrusted_python_is_parsed_not_run(tmp_path):
    sentinel = tmp_path / "execution"
    ref = make(tmp_path, "r.py", f"open({str(sentinel)!r}, 'w').write('ran')\n")
    sw.learn(ref)
    assert not sentinel.exists()
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "invalid.py", "def nope(!"))


def test_vega_lite_respects_data_and_dynamic_colors(tmp_path):
    ref, draft = pair("vega_lite")
    spec = json.loads(draft.read_bytes())
    spec["encoding"]["color"] = {"field": "day", "type": "nominal"}
    spec["width"] = "container"
    spec["mark"]["opacity"] = {"expr": "opacity"}
    target = make(tmp_path, "d.vl.json", json.dumps(spec))
    out = tmp_path / "out.json"
    report = sw.transfer(ref, target, out, strength=100)
    result = json.loads(out.read_bytes())
    assert report["passed"] and report["invariant_equal"]
    for k in ("mark", "encoding", "width", "data", "title"):
        assert result[k] == spec[k]
    assert "mark_color" in report["agent_review"]
    assert result["background"] == "#f3efe3"
    result["data"]["values"][0]["visits"] = 3000
    out.write_text(json.dumps(result), encoding="utf-8")
    contract = sw.plan(sw.learn(ref), target)
    assert not sw.check(contract, out, target=target, require_invariant=True)["passed"]


def test_chart_shorthand_mark_and_config_absent(tmp_path):
    draft = make(tmp_path, "d.vl.json", '{"data":{"values":[{"x":3}]},"mark":"line","encoding":{}}')
    dest = tmp_path / "new.json"
    report = sw.transfer(pair("vega_lite")[0], draft, dest, strength="strict")
    result = json.loads(dest.read_bytes())
    assert report["passed"] and result["mark"]["type"] == "line"
    assert result["config"]["axis"]["grid"] is True
    assert "mark" in report["agent_review"]


def test_ui_static_boundaries_and_global_roles(tmp_path, ui):
    source = """<html><style>
:root { --accent: #321; --gap: 8px }
body { line-height: 1.45; color: #123 }
h1 { line-height: 1.1 }
footer { gap: 4px }
button { background: var(--accent); color: #fff !important }
.icon::before { content: "body { color: #000 }" }
@media print { body { color: #000 } }
</style><script>const msg = "color: #abc";</script>
<a href="/keep">Target phrase</a></html>"""
    draft = make(tmp_path, "web.html", source)
    out = tmp_path / "next.html"
    report = sw.transfer(ui[0], draft, out, strength="strict")
    result = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    for expected in (
        "--accent: #a23521",
        "--gap: 28px",
        "line-height: 1.6",
        "h1 { line-height: 1.1 }",
        "gap: 4px",
        "#fffdf6 !important",
        'content: "body { color: #000 }"',
        "@media print { body { color: #000 } }",
        'const msg = "color: #abc";',
        'href="/keep">Target phrase',
    ):
        assert expected in result


def test_ui_injection_never_enters_profile(tmp_path):
    ref = make(
        tmp_path,
        "r.css",
        """body { color: #123; font-family: FakeName; background-image: url("secret.png") }
.card { border-radius: 2000px; }""",
    )
    profile = sw.learn(ref)
    assert set(profile["signals"]) == {"ink"}
    assert "secret" not in str(profile)


def test_workflow_yml_does_not_rewrite(tmp_path):
    draft = EXAMPLES / "workflow/review.yaml"
    ref = pair("pipeline")[0]
    out = tmp_path / "out.yaml"
    report = sw.transfer(ref, draft, out, strength=100)
    assert report["passed"] and report["notes"] and out.read_bytes() == draft.read_bytes()
    assert "on:" in out.read_text()
    for payload in (
        "jobs: &x {test: {steps: []}}\nnext: *x",
        "jobs: !!python/object/apply:os.system ['echo 1']",
        "jobs: {}\njobs: {}",
    ):
        with pytest.raises(sw.StyleError):
            sw.learn(make(tmp_path, "bad.yml", payload))
    assert yaml.safe_load("false") is False


def test_workflow_json_identical_data(tmp_path):
    ref, draft = pair("pipeline")
    out = tmp_path / "new.json"
    assert sw.transfer(ref, draft, out, strength=100)["passed"]
    assert json.loads(out.read_bytes()) == json.loads(draft.read_bytes())
    assert b'\n    "name"' in out.read_bytes()


@pytest.mark.parametrize(
    "text",
    ['{"mark":"bar","mark":"line"}', '{"mark":"pie"}', '{"mark":"line","width": NaN}', "[]", "{"],
)
def test_invalid_json(tmp_path, text):
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "bad.vl.json", text))


def test_invalid_inputs_rejected(tmp_path):
    with pytest.raises(sw.StyleError, match="Ambiguous"):
        sw.learn(make(tmp_path, "test.json", "{}"))
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "x.md", ""))
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "x.css", "/* no supported values */"))
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "x.txt", "\x00binary"))
    with pytest.raises(sw.StyleError):
        sw.learn(make(tmp_path, "x.gif", "unsupported"))
    with pytest.raises(sw.StyleError):
        sw.learn([])


def test_ui_action_link_and_descendant_selectors(tmp_path):
    ref = make(
        tmp_path,
        "ref.html",
        """<html><style>
body { background: #f3efe3; color: #173b32; }
a.btn { background: #a23521; color: #ffffff; }
a.btn-secondary { background: #a23521; color: #ffffff; }
</style><a class="btn" href="#go">Go</a></html>""",
    )
    draft = make(
        tmp_path,
        "draft.html",
        """<html><style>
body { background: #ffffff; color: #1e293b; font-size: 16px; }
body .card-inner { background: #f1f5f9; }
body .footnote { font-size: 11px; }
a.btn { background: #224bca; color: #ffffff; border-radius: 12px; }
</style><a class="btn" href="#buy">Buy</a></html>""",
    )
    ref_sig = sw.learn(ref)["signals"]
    assert ref_sig["accent"]["value"] == "#a23521"
    assert ref_sig["button_ink"]["value"] == "#ffffff"
    assert "surface" not in ref_sig

    draft_sig = sw.learn(draft)["signals"]
    assert draft_sig["page_bg"]["value"] == "#ffffff"
    assert draft_sig["surface"]["value"] == "#f1f5f9"
    assert draft_sig["body_size"]["value"] == 16
    assert draft_sig["button_ink"]["value"] == "#ffffff"

    out = tmp_path / "out.html"
    report = sw.transfer(ref, draft, out, strength=100)
    html = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    assert "a.btn { background: #a23521; color: #ffffff; border-radius: 12px; }" in html
    assert "body .card-inner { background: #f1f5f9; }" in html
    assert "body .footnote { font-size: 11px; }" in html


def test_ui_modern_css_syntax_and_root_body_sync(tmp_path, ui):
    modern = make(
        tmp_path,
        "modern.html",
        """<html><style>
@layer base {
  body { background: #0f172a; color: #f8fafc; font-family: "Inter", system-ui, sans-serif; }
}
:root { --color-primary: #3b82f6; }
h1 { color: rgb(17, 24, 39); font-size: 2rem; }
.card { background: hsl(210, 40%, 98%); border: 1px solid #e2e8f0; border-radius: 0.75rem; }
</style><h1>Title</h1></html>""",
    )
    sig = sw.learn(modern)["signals"]
    assert sig["page_bg"]["value"] == "#0f172a"
    assert sig["ink"]["value"] == "#f8fafc"
    assert sig["accent"]["value"] == "#3b82f6"
    assert sig["heading_ink"]["value"] == "#111827"
    assert sig["heading_size"]["value"] == 32
    assert sig["surface"]["value"] == "#f8fafc"
    assert sig["border"]["value"] == "#e2e8f0"
    assert sig["font"]["value"] == "Inter"
    assert sig["radius"]["value"] == 12

    out = tmp_path / "modern-out.html"
    report = sw.transfer(ui[0], modern, out, strength=100)
    result = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    assert "Georgia, system-ui, sans-serif" in result
    assert "font-size: 3rem;" in result
    assert "border: 1px solid #c7c9b4;" in result

    synced = make(
        tmp_path,
        "synced.html",
        """<html><style>
:root { --bg: #ffffff; --ink: #111111; }
body { background: #ffffff; color: #111111; }
</style><p>Body</p></html>""",
    )
    synced_out = tmp_path / "synced-out.html"
    sync_rep = sw.transfer(ui[0], synced, synced_out, strength=0, axes={"palette": 100})
    synced_text = synced_out.read_text("utf-8")
    assert sync_rep["passed"] and sync_rep["invariant_equal"]
    assert "--bg: #f3efe3;" in synced_text and "background: #f3efe3;" in synced_text
    assert "--ink: #173b32;" in synced_text and "color: #173b32;" in synced_text

    diverged = make(
        tmp_path,
        "diverged.html",
        "<html><style>:root { --bg: #ffffff; } body { background: #eeeeee; }</style></html>",
    )
    div_out = tmp_path / "diverged-out.html"
    div_rep = sw.transfer(ui[0], diverged, div_out, strength=0, axes={"palette": 100})
    assert any("different values" in n for n in div_rep["notes"])


def test_markdown_multiline_html_comment_inline_html_and_nested_lists(tmp_path):
    ref = pair("markdown")[0]
    draft_text = """# Checklist

<!--
- comment before blank

- comment after blank
-->

<b>Note:</b> immediate list below inline tag
- first inline item
- second inline item

## Nested

- level 1
  - level 2
    - level 3

1. parent step
    - child step

Paragraph before indented code block.

    - four-space indented code block stays untouched
"""
    draft = make(tmp_path, "nested.md", draft_text)
    out = tmp_path / "nested-out.md"
    report = sw.transfer(ref, draft, out, strength=100)
    result = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    assert "- comment before blank\n\n- comment after blank" in result
    assert "* first inline item\n* second inline item" in result
    assert "* level 1\n  * level 2\n    * level 3" in result
    assert "1) parent step\n    * child step" in result
    assert "    - four-space indented code block stays untouched" in result


def test_writing_urls_abbreviations_and_chinese_prefixes(tmp_path):
    zh = make(
        tmp_path,
        "zh.txt",
        "请求超时了。先前的测试记录保存在 https://example.com/log?id=42 。"
        "别人说过自我检查很重要。把数据写入磁盘后系统崩溃了。\n",
    )
    zh_sig = sw.learn(zh)["signals"]
    assert zh_sig["sentences_per_paragraph"]["value"] == 4
    assert zh_sig["voice"]["value"] == "impersonal"
    assert zh_sig["opening"]["value"] == "statement"
    assert zh_sig["question_pct"]["value"] == 0
    assert zh_sig["sentence_flow"]["value"] == "statement > statement > statement > statement"

    en = make(
        tmp_path,
        "en.txt",
        "See Fig. 1 for details from Acme Inc. on Jan. 5 in v1.2.3. "
        "The system ran at 99.5% uptime.\n",
    )
    en_sig = sw.learn(en)["signals"]
    assert en_sig["sentences_per_paragraph"]["value"] == 2
    assert en_sig["sentence_flow"]["value"] == "quantified > quantified"


def test_vega_lite_named_and_short_hex_colors(tmp_path):
    ref, _ = pair("vega_lite")
    draft = make(
        tmp_path,
        "named.vl.json",
        json.dumps(
            {
                "background": "white",
                "mark": {"type": "bar", "color": "steelblue"},
                "config": {"axis": {"labelColor": "#333"}},
                "data": {"values": [{"x": "A", "y": 5}]},
                "encoding": {"x": {"field": "x"}, "y": {"field": "y"}},
            }
        ),
    )
    out = tmp_path / "named-out.json"
    report = sw.transfer(ref, draft, out, strength=100)
    result = json.loads(out.read_bytes())
    assert report["passed"] and report["invariant_equal"]
    assert result["background"] == "#f3efe3"
    assert result["mark"]["color"] == "#a23521"
    assert result["config"]["axis"]["labelColor"] == "#173b32"
