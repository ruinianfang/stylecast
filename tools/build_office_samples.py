"""Rebuild the optional Office fixtures from synthetic text and native components."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt as Wpt
from docx.shared import RGBColor as Wrgb
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor as Prgb
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches
from pptx.util import Pt as Ppt

OUT = Path(__file__).resolve().parents[1] / "examples" / "office"
THEMES = {
    "reference": ("Georgia", "173B32", "A23521", "F3EFE3"),
    "draft": ("Arial", "172345", "224BCA", "F2F5FF"),
}


def word(name):
    reference = name == "reference"
    font, ink, accent, _ = THEMES[name]
    content = (
        (
            "A morning in the orchard",
            "Inspection route",
            "Walk the northern row before picking. Mark any damaged branches in the field notebook.",
            "Storage record",
            "Weigh every crate before it enters cold storage. Use a separate tag for each harvest.",
            [("Plot", "Crates"), ("Pear trees", "24"), ("Stone fruit", "17")],
            "Orchard log",
        )
        if reference
        else (
            "The neighborhood tool library",
            "Weekend hours",
            "Borrow a hand tool at the east counter on Saturday. Bring your library card and a canvas bag.",
            "Return procedure",
            "Wipe the handle and return the item through the staffed desk. Report a loose screw before the next loan.",
            [("Tool", "Available"), ("Hand drill", "8"), ("Clamp", "12")],
            "Loans desk",
        )
    )
    title, heading1, paragraph1, heading2, paragraph2, rows, footer = content
    doc = Document()
    doc.core_properties.title = title
    doc.core_properties.author = "StyleCast"
    section = doc.sections[0]
    for side in ("top", "bottom", "left", "right"):
        setattr(section, side + "_margin", Wpt(68 if reference else 54))
    section.footer.paragraphs[0].text = footer
    # Include both inherited and explicit formatting in the fixtures.
    for style, pts, gap, hue, bold in (
        ("Normal", 12 if reference else 11, 11 if reference else 7, ink, False),
        ("Title", 28 if reference else 21, 18 if reference else 12, accent, not reference),
        ("Heading 1", 17 if reference else 14, 8 if reference else 5, ink, True),
    ):
        s = doc.styles[style]
        s.font.name = font
        s.font.size = Wpt(pts)
        s.font.color.rgb = Wrgb.from_string(hue)
        s.font.bold = bold
        s.paragraph_format.space_after = Wpt(gap)
    doc.add_heading(title, level=0)
    for heading, paragraph in ((heading1, paragraph1), (heading2, paragraph2)):
        doc.add_heading(heading, level=1)
        doc.add_paragraph(paragraph)
    table = doc.add_table(rows=0, cols=2)
    table.style = "Light Shading Accent 1"
    for row in rows:
        cells = table.add_row().cells
        for cell, label in zip(cells, row, strict=True):
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if reference else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(label)
            run.font.name = font
            run.font.size = Wpt(12 if reference else 10)
    doc.save(OUT / (name + ".docx"))


def slides(name):
    reference = name == "reference"
    font, ink, accent, canvas = THEMES[name]
    text = (
        [
            (
                "Reading a tidal marsh",
                "Follow the salt line left by the last high tide.\nMap reed beds before recording bird calls.",
            ),
            ("Counts by estuary", "Survey period   /   September"),
        ]
        if reference
        else [
            (
                "The repair workshop",
                "Bring a lamp, a radio or a small appliance.\nVolunteer mentors will help diagnose the fault.",
            ),
            ("Devices restored", "Workshop log   /   March"),
        ]
    )
    deck = Presentation()
    deck.core_properties.author = "StyleCast"
    deck.core_properties.last_modified_by = "StyleCast"
    deck.core_properties.title = text[0][0]
    deck.slide_width = Inches(13 + 1 / 3)
    deck.slide_height = Inches(7.5)
    x = 0.94 if reference else 0.65
    for i, (heading, description) in enumerate(text):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = Prgb.from_string(canvas)
        rule = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(x), Inches(0.52), Inches(0.8), Inches(0.055)
        )
        rule.fill.solid()
        rule.fill.fore_color.rgb = Prgb.from_string(accent)
        rule.line.fill.background()
        for is_title, value in ((True, heading), (False, description)):
            y = (0.94 if reference else 0.74) if is_title else (2.54 if reference else 2.06)
            height = 1.26 if is_title else 1.32
            shape = slide.shapes.add_textbox(
                Inches(x), Inches(y), Inches(11.4 if reference else 11.9), Inches(height)
            )
            frame = shape.text_frame
            frame.word_wrap = True
            frame.auto_size = None
            frame.margin_left = frame.margin_right = 0
            for j, line in enumerate(value.splitlines()):
                p = frame.add_paragraph() if j else frame.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                r = p.add_run()
                r.text = line
                r.font.name = font
                r.font.bold = is_title and not reference
                r.font.size = Ppt(
                    (44 if reference else 34) if is_title else (21 if reference else 18)
                )
                r.font.color.rgb = Prgb.from_string(accent if is_title else ink)
        if i == 1:
            data = CategoryChartData()
            data.categories = (
                ["Inlet", "Bay", "North"] if reference else ["Radios", "Lamps", "Fans"]
            )
            data.add_series(
                "Egrets" if reference else "Repairs", [31, 54, 26] if reference else [8, 12, 7]
            )
            chart = slide.shapes.add_chart(
                XL_CHART_TYPE.COLUMN_CLUSTERED,
                Inches(0.94),
                Inches(4.1),
                Inches(10.8),
                Inches(2.65),
                data,
            ).chart
            chart.has_legend = False
            chart.series[0].format.fill.solid()
            chart.series[0].format.fill.fore_color.rgb = Prgb.from_string(ink)
        slide.notes_slide.notes_text_frame.text = (
            "Marsh survey notes" if reference else "Repair desk notes"
        ) + f" / {i + 1}"
    deck.save(OUT / (name + ".pptx"))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for role in THEMES:
        word(role)
        slides(role)
