from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CASES = {
    "prose": "writing/draft.txt",
    "markdown": "document/draft.md",
    "docx": "office/draft.docx",
    "ecmascript": "frontend/draft.ts",
    "svg": "chart/draft.svg",
    "slide_markdown": "slides/draft.slides.md",
    "pptx": "office/draft.pptx",
    "python": "code/draft.py",
    "web": "ui/draft.html",
    "vega_lite": "chart/draft.vl.json",
    "checklist": "workflow/draft.workflow.md",
    "pipeline": "workflow/draft.workflow.json",
}


def pair(name):
    draft = EXAMPLES / CASES[name]
    return draft.with_name(draft.name.replace("draft", "reference", 1)), draft


@pytest.fixture
def ui():
    return pair("web")


@pytest.fixture
def prose():
    return pair("prose")
