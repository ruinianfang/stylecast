from pathlib import Path

import pytest
from conftest import pair
from lxml import etree

import stylecast as sw


@pytest.mark.parametrize("suffix", [".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"])
def test_frontend_unicode_regex_and_template(tmp_path, suffix):
    draft = tmp_path / ("d" + suffix)
    source = """// demo
function banner() {
    const text = "地图";
    const re = /["']/;
    const raw = `标题
    同样保留原有空格`;
    return "hello" + text + raw;
}
"""
    draft.write_bytes(b"\xef\xbb\xbf" + source.encode())
    out = tmp_path / ("new" + suffix)
    report = sw.transfer(pair("ecmascript")[0], draft, out, strength=100)
    text = out.read_text(encoding="utf-8-sig")
    assert report["invariant_equal"] and report["changed"]
    assert "  const text = '地图';" in text
    assert "    同样保留原有空格`;" in text
    assert """/["']/;""" in text
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


def test_tsx_preserves_multiline_jsx_and_expressions(tmp_path):
    draft = tmp_path / "card.tsx"
    draft.write_text(
        """export function Card({label}: {label:string}) {
    const id = "panel";
    return <article id={id}>
        Keep this text with {label}
    </article>
}
""",
        encoding="utf-8",
    )
    out = tmp_path / "result.tsx"
    report = sw.transfer(pair("ecmascript")[0], draft, out, strength="strict")
    assert report["passed"] and "  const id = 'panel'" in out.read_text()
    assert "        Keep this text with {label}" in out.read_text()


def test_javascript_semantics_and_restricted_strings(tmp_path):
    ref = pair("ecmascript")[0]
    draft = tmp_path / "draft.js"
    draft.write_text("""const message = "can't";
const newline = "a\\nb";
function item() {
    return "value";
}
""")
    out = tmp_path / "result.js"
    report = sw.transfer(ref, draft, out, strength=100)
    assert report["passed"] and '''"can't"''' in out.read_text() and '"a\\nb"' in out.read_text()
    p = sw.plan(sw.learn(ref), draft)
    out.write_text(out.read_text().replace("return 'value'", "return\n'value'"))
    assert not sw.check(p, out, target=draft, require_invariant=True)["passed"]
    draft.write_text("const = (x => 3;")
    with pytest.raises(sw.StyleError):
        sw.learn(draft)


def test_svg_multiseries_and_attribute_preservation(tmp_path):
    ref, origin = pair("svg")
    draft = tmp_path / "draft.svg"
    raw = origin.read_text().replace('fill="#224bca"', 'fill="#ab1020"', 1)
    draft.write_text(raw)
    out = tmp_path / "new.svg"
    report = sw.transfer(ref, draft, out, strength=100)
    assert report["passed"] and report["notes"]
    assert "mark_color" in report["agent_review"]
    result = out.read_text()
    assert result.count("#224bca") == 2 and result.count("#ab1020") == 1
    tree = etree.parse(str(out))
    bars = tree.xpath("//*[@data-count]")
    assert [n.get("data-count") for n in bars] == ["8", "12", "7"]
    assert [n.get("height") for n in bars] == ["80", "120", "70"]


def test_svg_no_unsafe_payloads_from_reference(tmp_path):
    sample = tmp_path / "ref.svg"
    sample.write_text("""<svg xmlns="http://www.w3.org/2000/svg">
    <script>unexpected()</script>
    <defs><rect fill="#012345" width="5"/></defs>
    <rect fill="#123" width="40"/>
    <image href="https://example.org/tracking.png"/>
    </svg>""")
    profile = sw.learn(sample)
    assert set(profile["signals"]) == {"mark_color"}
    assert profile["signals"]["mark_color"]["value"] == "#112233"
    out = tmp_path / "result.svg"
    assert sw.transfer(sample, pair("svg")[1], out, strength=100)["passed"]
    assert "unexpected" not in out.read_text() and "tracking" not in out.read_text()
    sample.write_text('<!DOCTYPE svg [<!ENTITY code "bad">]><svg>&code;</svg>')
    with pytest.raises(sw.StyleError):
        sw.learn(sample)


def test_svg_shape_edits_are_detected(tmp_path):
    ref, target = pair("svg")
    p = sw.plan(sw.learn(ref), target)
    out = Path(tmp_path) / "changed.svg"
    out.write_text(target.read_text().replace('height="120"', 'height="72"'))
    assert not sw.check(p, out, target=target, require_invariant=True)["passed"]


def test_tsx_aligned_call_indent_and_jsx_attribute_quotes(tmp_path):
    draft = tmp_path / "panel.tsx"
    draft.write_text(
        """export function Panel() {
    const title = "Dashboard";
    const result = compute(first,
                           second);
    return (
        <Button label="Submit" aria-label="Save">
            Hello world
        </Button>
    );
}
""",
        encoding="utf-8",
    )
    assert sw.learn(draft)["signals"]["indent"]["value"] == "spaces_4"
    out = tmp_path / "panel-out.tsx"
    report = sw.transfer(pair("ecmascript")[0], draft, out, strength=100)
    text = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    assert "  const title = 'Dashboard';" in text
    assert 'label="Submit" aria-label="Save"' in text
    assert report["style"]["features"]["indent"]["actual"] == "spaces_2"


def test_svg_inline_style_attributes_and_named_colors(tmp_path):
    ref, _ = pair("svg")
    draft = tmp_path / "inline.svg"
    draft.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">
  <rect width="100%" height="100%" style="fill: white"/>
  <text class="title" x="200" y="30" style="font-size: 16px; fill: #222222">Sales</text>
  <path d="M 40 250 L 360 250" class="axis" style="stroke: lightgray; stroke-width: 1"/>
  <rect x="60" y="120" width="50" height="130" style="fill: steelblue; stroke-linejoin: round"/>
</svg>
""",
        encoding="utf-8",
    )
    sig = sw.learn(draft)["signals"]
    assert sig["background"]["value"] == "#ffffff"
    assert sig["mark_color"]["value"] == "#4682b4"
    assert sig["title_size"]["value"] == 16
    assert sig["grid_color"]["value"] == "#d3d3d3"

    out = tmp_path / "inline-out.svg"
    report = sw.transfer(ref, draft, out, strength=100)
    result = out.read_text("utf-8")
    assert report["passed"] and report["invariant_equal"]
    assert "stroke-linejoin: round" in result
    assert "#a23521" in result and "#f3efe3" in result
