import io
import re
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from conftest import pair
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

import stylecast as sw


def parts(path):
    with ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


@pytest.mark.parametrize("name", ["docx", "pptx"])
def test_native_roundtrip_other_parts_remain_identical(tmp_path, name):
    ref, draft = pair(name)
    out = tmp_path / f"out.{name}"
    report = sw.transfer(ref, draft, out, strength="strict")
    assert report["passed"] and report["style"]["score"] == 100 and report["changed"]
    before, after = parts(draft), parts(out)
    assert after.keys() == before.keys()
    changed = {k for k, v in after.items() if v != before[k]}
    if name == "docx":
        assert changed == {"word/document.xml"}
        old, new = (Document(path) for path in (draft, out))
        assert [p.text for p in old.paragraphs] == [p.text for p in new.paragraphs]
        assert len(new.tables) == 1
        assert new.tables[0].cell(1, 1).text == "8"
        assert new.paragraphs[0].runs[0].font.size.pt == 28
        assert new.paragraphs[0].runs[0].font.name == "Georgia"
        assert new.sections[0].footer.paragraphs[0].text == "Loans desk"
    else:
        assert changed == {"ppt/slides/slide1.xml", "ppt/slides/slide2.xml"}
        assert any(n.startswith("ppt/embeddings/") for n in after)
        new = Presentation(out)
        assert len(new.slides) == 2
        assert new.slides[0].shapes[1].text == "The repair workshop"
        assert new.slides[0].shapes[1].left == new.slides[0].shapes[0].left
        assert str(new.slides[0].shapes[0].fill.fore_color.rgb) == "A23521"
        assert new.slides[1].notes_slide.notes_text_frame.text == "Repair desk notes / 2"
        chart = new.slides[1].shapes[-1].chart
        assert chart.series[0].values == (8.0, 12.0, 7.0)


def test_slide_collision_blocks_new_geometry(tmp_path):
    ref, draft = pair("pptx")
    colliding = tmp_path / "collision.pptx"
    deck = Presentation(ref)
    for slide in deck.slides:
        slide.shapes[2].top = slide.shapes[1].top
    deck.save(colliding)
    out = tmp_path / "new.pptx"
    report = sw.transfer(colliding, draft, out, strength="strict")
    old, new = Presentation(draft), Presentation(out)
    assert report["passed"] and "body_y" in report["agent_review"]
    assert new.slides[0].shapes[2].top == old.slides[0].shapes[2].top


def test_pptx_preserves_multi_column_layout_and_media(tmp_path):
    ref, draft = pair("pptx")
    deck = Presentation(draft)
    slide = deck.slides[0]
    more = slide.shapes.add_textbox(Inches(7), Inches(4), Inches(4), Inches(1))
    more.text = "Second column"
    png = io.BytesIO()
    Image.new("RGB", (20, 20), "#ccddee").save(png, format="PNG")
    slide.shapes.add_picture(png, Inches(8), Inches(5))
    target = tmp_path / "many.pptx"
    deck.save(target)
    out = tmp_path / "final.pptx"
    report = sw.transfer(ref, target, out, strength="strict")
    assert report["passed"] and any("Multiple boxes" in x for x in report["notes"])
    updated = Presentation(out)
    assert updated.slides[0].shapes[3].left == more.left
    assert updated.slides[0].shapes[3].text == more.text
    assert parts(out)["ppt/media/image1.png"] == png.getvalue()


def test_native_mixed_bold_and_hyperlink_are_preserved(tmp_path):
    ref, draft = pair("docx")
    doc = Document(draft)
    doc.paragraphs[2].add_run(" Important.").bold = True
    doc.add_paragraph("Plain supporting evidence.")
    target = tmp_path / "bold.docx"
    doc.save(target)
    out = tmp_path / "final.docx"
    assert sw.transfer(ref, target, out, strength="strict")["passed"]
    assert Document(out).paragraphs[2].runs[-1].bold is True

    ref, draft = pair("pptx")
    deck = Presentation(draft)
    run = deck.slides[0].shapes[2].text_frame.paragraphs[0].runs[0]
    run.hyperlink.address = "https://example.org/keep"
    target = tmp_path / "linked.pptx"
    deck.save(target)
    out = tmp_path / "final.pptx"
    assert sw.transfer(ref, target, out, strength=100)["passed"]
    result = Presentation(out)
    linked = result.slides[0].shapes[2].text_frame.paragraphs[0].runs[0]
    assert linked.hyperlink.address == "https://example.org/keep"


@pytest.mark.parametrize(
    "kind", ["notzip", "doctype", "missing", "signed", "macro", "broken", "many"]
)
def test_unsafe_office_fails_cleanly(tmp_path, kind):
    path = tmp_path / "bad.docx"
    if kind == "notzip":
        path.write_bytes(b"fake")
    else:
        with ZipFile(path, "w", ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", b"<Types/>")
            if kind == "doctype":
                z.writestr(
                    "word/document.xml", b'<!DOCTYPE doc [<!ENTITY e "hidden">]><doc>&e;</doc>'
                )
            elif kind != "missing":
                z.writestr("word/document.xml", b"<invalid")
            if kind == "signed":
                z.writestr("_xmlsignatures/sig.xml", b"empty")
            if kind == "macro":
                z.writestr("word/vbaProject.bin", b"empty")
            if kind == "many":
                for n in range(5000):
                    z.writestr(str(n), b"x")
    with pytest.raises(sw.StyleError):
        sw.learn(path)


@pytest.mark.parametrize("extension", ["png", "jpg", "webp"])
def test_visual_reference_reaches_web_and_chart(tmp_path, extension, ui):
    sample = tmp_path / f"source.{extension}"
    im = Image.new("RGB", (160, 100), "#ffffee")
    im.paste("#121921", (8, 8, 58, 35))
    im.paste("#c43713", (65, 40, 120, 75))
    im.save(sample)
    profile = sw.learn(sample)
    assert profile["format"] == "image"
    assert set(profile["signals"]) == {"background", "accent", "ink"}
    assert all(re.fullmatch(r"#[a-f0-9]{6}", x["value"]) for x in profile["signals"].values())
    for target in (ui[1], pair("vega_lite")[1]):
        path = tmp_path / target.name
        result = sw.transfer(sample, target, path, strength=100, require_references=True)
        assert result["passed"] and result["guard"]["overlap"] == "unchecked"
        assert result["guard"]["image_references_without_ocr"] == 1
        assert result["style"]["score"] == 100
        assert profile["signals"]["accent"]["value"] in path.read_text()
    with pytest.raises(sw.StyleError):
        sw.transfer(sample, sample, tmp_path / f"copy.{extension}")
    with pytest.raises(sw.StyleError):
        sw.plan(profile, pair("prose")[1])


def test_animated_image_and_invalid_bytes_rejected(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"not an image")
    with pytest.raises(sw.StyleError):
        sw.learn(path)
    im = Image.new("RGB", (8, 8), "white")
    im.save(path, save_all=True, append_images=[Image.new("RGB", (8, 8), "red")])
    with pytest.raises(sw.StyleError):
        sw.learn(path)


def test_pptx_theme_colors_bgref_and_alpha_preservation(tmp_path):
    themed = tmp_path / "themed.pptx"
    with ZipFile(themed, "w", ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        z.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rIdM"/></p:sldMasterIdLst>'
            '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/>'
            "</p:presentation>",
        )
        z.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdM" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
            "</Relationships>",
        )
        z.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sldMaster xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            "<p:txStyles>"
            '<p:titleStyle><a:lvl1pPr><a:defRPr sz="3600"/></a:lvl1pPr></p:titleStyle>'
            '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle>'
            "</p:txStyles>"
            "</p:sldMaster>",
        )
        z.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdT" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
            "</Relationships>",
        )
        z.writestr(
            "ppt/theme/theme1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Custom">'
            "<a:themeElements>"
            '<a:clrScheme name="Custom">'
            '<a:dk1><a:srgbClr val="112233"/></a:dk1>'
            '<a:lt1><a:srgbClr val="FBFBFD"/></a:lt1>'
            "</a:clrScheme>"
            '<a:fontScheme name="Custom">'
            '<a:majorFont><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/></a:majorFont>'
            '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface="SimSun"/></a:minorFont>'
            "</a:fontScheme>"
            "</a:themeElements></a:theme>",
        )
        z.writestr(
            "ppt/slides/slide1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr/>'
            '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"><a:solidFill><a:schemeClr val="dk1"/></a:solidFill>'
            '<a:latin typeface="+mj-lt"/></a:rPr><a:t>Overview</a:t></a:r></a:p></p:txBody></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr><p:ph idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
            '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"><a:solidFill><a:srgbClr val="334455"><a:alpha val="90000"/></a:srgbClr></a:solidFill>'
            '<a:latin typeface="+mn-lt"/></a:rPr><a:t>Summary text</a:t></a:r></a:p></p:txBody></p:sp>'
            "</p:spTree></p:cSld></p:sld>",
        )

    sig = sw.learn(themed)["signals"]
    assert sig["background"]["value"] == "#fbfbfd"
    assert sig["title_color"]["value"] == "#112233"
    assert sig["title_font"]["value"] == "Calibri"
    assert sig["title_size"]["value"] == 36
    assert sig["body_color"]["value"] == "#334455"
    assert sig["body_font"]["value"] == "Arial"
    assert sig["body_size"]["value"] == 18

    out = tmp_path / "themed-out.pptx"
    report = sw.transfer(pair("pptx")[0], themed, out, strength=100)
    assert report["passed"] and report["invariant_equal"]
    assert report["style"]["features"]["background"]["status"] == "ok"
    assert report["style"]["features"]["title_color"]["status"] == "ok"
    assert report["style"]["features"]["body_color"]["status"] == "ok"
    slide_xml = parts(out)["ppt/slides/slide1.xml"].decode("utf-8")
    assert 'alpha val="90000"' in slide_xml
    assert "bgRef" not in slide_xml


def test_ooxml_rejects_streaming_overflow(tmp_path, monkeypatch):
    from stylecast.scripts.adapters import ooxml

    path = tmp_path / "oversize.docx"
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", b"<Types/>")
        z.writestr("word/document.xml", b"x" * 2048)

    monkeypatch.setattr(ooxml, "LIMIT", 1024)
    with pytest.raises(sw.StyleError, match="96 MiB"):
        ooxml.Package(path.read_bytes(), "word/document.xml")


def test_visual_reference_with_explicit_target_domain(tmp_path, ui):
    shot = tmp_path / "shot.png"
    im = Image.new("RGB", (160, 100), "#ffffee")
    im.paste("#121921", (8, 8, 58, 35))
    im.paste("#c43713", (65, 40, 120, 75))
    im.save(shot)

    out_html = tmp_path / "styled.html"
    report = sw.transfer(shot, ui[1], out_html, domain="ui", strength=100)
    assert report["passed"] and report["written"] and report["style"]["score"] == 100

    with pytest.raises(sw.StyleError, match="Unsupported file type"):
        sw.transfer(shot, ui[1], tmp_path / "bad.html", domain="writing", strength=100)
