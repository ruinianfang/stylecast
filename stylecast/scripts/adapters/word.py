"""Style Word paragraphs by role while retaining the target's styles and related parts."""

from __future__ import annotations

import re

from ..model import Adapter, Observation, Source, StyleError, metric, sequence
from ..patterns import role_path
from .ooxml import FONTS, NS, Collector, Package, ensure, rgb, tag, type_features

DOC = "word/document.xml"
STYLES = "word/styles.xml"
W_VAL = tag("w:val")
RUN_ORDER = tuple(
    "w:" + x
    for x in [
        "rStyle",
        "rFonts",
        "b",
        "bCs",
        "i",
        "iCs",
        "caps",
        "smallCaps",
        "strike",
        "dstrike",
        "outline",
        "shadow",
        "emboss",
        "imprint",
        "noProof",
        "snapToGrid",
        "vanish",
        "webHidden",
        "color",
        "spacing",
        "w",
        "kern",
        "position",
        "sz",
        "szCs",
        "highlight",
        "u",
        "effect",
        "bdr",
        "shd",
        "fitText",
        "vertAlign",
        "rtl",
        "cs",
        "em",
        "lang",
        "eastAsianLayout",
        "specVanish",
        "oMath",
        "rPrChange",
    ]
)
PARA_ORDER = tuple(
    "w:" + x
    for x in [
        "pStyle",
        "keepNext",
        "keepLines",
        "pageBreakBefore",
        "framePr",
        "widowControl",
        "numPr",
        "suppressLineNumbers",
        "pBdr",
        "shd",
        "tabs",
        "suppressAutoHyphens",
        "kinsoku",
        "wordWrap",
        "overflowPunct",
        "topLinePunct",
        "autoSpaceDE",
        "autoSpaceDN",
        "bidi",
        "adjustRightInd",
        "snapToGrid",
        "spacing",
        "ind",
        "contextualSpacing",
        "mirrorIndents",
        "suppressOverlap",
        "jc",
        "textDirection",
        "textAlignment",
        "textboxTightWrap",
        "outlineLvl",
        "divId",
        "cnfStyle",
        "rPr",
        "sectPr",
        "pPrChange",
    ]
)


def child_val(root, key, attr="val"):
    if root is None:
        return None
    elem = root.find(key, NS)
    return elem.get(tag("w:" + attr)) if elem is not None else None


class Styles:
    def __init__(self, doc):
        self.mapping = {}
        self.defaults = {"p": None, "r": None}
        self.normal = "Normal"
        if STYLES in doc.parts:
            styles = doc.root(STYLES)
            for s in styles.findall("w:style", NS):
                sid = s.get(tag("w:styleId"))
                if sid:
                    self.mapping[sid] = s
                    if s.get(tag("w:type")) == "paragraph" and s.get(tag("w:default")) == "1":
                        self.normal = sid
            for k in ("p", "r"):
                self.defaults[k] = styles.find(f"w:docDefaults/w:{k}PrDefault/w:{k}Pr", NS)

    def chain(self, style):
        result = []
        seen = set()
        while style in self.mapping and style not in seen and len(result) < 32:
            seen.add(style)
            node = self.mapping[style]
            result.append(node)
            style = child_val(node, "w:basedOn")
        return result

    def describe(self, para):
        key = child_val(para, "w:pPr/w:pStyle") or self.normal
        chain = self.chain(key)
        names = [key, *(child_val(s, "w:name") or "" for s in chain)]
        heading = any(re.fullmatch(r"(?i)(heading|标题)\s*[1-9]?", n) for n in names)
        title = any(
            n.casefold() in ("title", "document title", "文档标题", "主标题") for n in names
        )
        outline = child_val(para, "w:pPr/w:outlineLvl")
        if any(p.tag == tag("w:tc") for p in para.iterancestors()):
            role = "table"
        elif title:
            role = "title"
        elif heading or (outline is not None and outline != "9"):
            role = "heading"
        else:
            role = "body"
        return role, chain

    def inherited(self, node, kind, chain):
        props = [node.find(f"w:{kind}Pr", NS)]
        if kind == "r":
            char = child_val(node, "w:rPr/w:rStyle")
            chain = self.chain(char) + chain
        props.extend(s.find(f"w:{kind}Pr", NS) for s in chain)
        props.append(self.defaults[kind])
        return [p for p in props if p is not None]


def first(props, element, key="val"):
    for p in props:
        node = p.find("w:" + element, NS)
        if node is not None:
            value = node.get(tag("w:" + key))
            if value is not None:
                return value
            if element == "b":
                return "1"
    return None


def run_values(props):
    size = first(props, "sz")
    bold = first(props, "b")
    fonts = [first(props, "rFonts", attr) for attr in ("ascii", "eastAsia", "hAnsi")]
    return {
        "size": int(size) / 2 if size and size.isdigit() else None,
        "font": next((v for v in fonts if v in FONTS), None),
        "bold": "no" if bold in ("false", "0", "off", None) else "yes",
        "color": rgb(first(props, "color")),
    }


def set_run(run, goals):
    if not goals:
        return
    props = ensure(run, "w:rPr", ("w:rPr", "w:t", "w:tab", "w:br", "w:drawing"))
    if "font" in goals:
        node = ensure(props, "w:rFonts", RUN_ORDER)
        for k in ("ascii", "hAnsi", "eastAsia"):
            node.set(tag("w:" + k), goals["font"])
        for k in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
            node.attrib.pop(tag("w:" + k), None)
    if "bold" in goals:
        ensure(props, "w:b", RUN_ORDER).set(W_VAL, "1" if goals["bold"] == "yes" else "0")
    if "color" in goals:
        node = ensure(props, "w:color", RUN_ORDER)
        node.set(W_VAL, goals["color"][1:].upper())
        for k in ("themeColor", "themeShade", "themeTint"):
            node.attrib.pop(tag("w:" + k), None)
    if "size" in goals:
        ensure(props, "w:sz", RUN_ORDER).set(W_VAL, str(round(goals["size"] * 2)))


def set_para(para, role, goals):
    align = goals.get(role + "_align")
    after = goals.get(role + "_after")
    if align is None and after is None:
        return
    props = ensure(para, "w:pPr", ("w:pPr", "w:r", "w:hyperlink", "w:bookmarkStart", "w:fldSimple"))
    if align is not None:
        ensure(props, "w:jc", PARA_ORDER).set(W_VAL, align)
    if after is not None:
        node = ensure(props, "w:spacing", PARA_ORDER)
        node.set(tag("w:after"), str(round(after * 20)))
        for k in ("afterLines", "afterAutospacing"):
            node.attrib.pop(tag("w:" + k), None)


ROLES = ("title", "heading", "body", "table")
MARGINS = ("top", "bottom", "left", "right")


class Word(Adapter):
    domain, format, extensions = "document", "docx", (".docx",)
    features = {
        **type_features(ROLES, ("left", "right", "center", "both", "start", "end")),
        **{
            role + "_after": metric(
                "layout", role + " spacing after (pt)", 15, 18, high=80, step=0.5, auto=True
            )
            for role in ROLES
        },
        **{
            "margin_" + k: metric(
                "layout", k + " margin (pt)", 60, 48, low=12, high=160, step=0.5, auto=True
            )
            for k in MARGINS
        },
        "block_order": sequence(
            "structure", "Paragraph roles (adjacent repeats grouped)", 55, ROLES
        ),
        "headings": metric("structure", "Word heading paragraphs", 65, 6, high=10000),
        "tables": metric("structure", "Tables", 70, 3, high=10000),
    }

    def _open(self, source):
        package = Package(source.data, DOC)
        root = package.root(DOC)
        if root.tag != tag("w:document") or root.find("w:body", NS) is None:
            raise StyleError("Expected a WordprocessingML document body")
        return package, root, Styles(package)

    def observe(self, source: Source) -> Observation:
        doc, root, styles = self._open(source)
        collect = Collector(self.features)
        text = []
        order = []
        headings = 0
        for para in root.iter(tag("w:p")):
            line = "".join(t.text or "" for t in para.iter(tag("w:t")))
            text.append(line)
            if not line.strip():
                continue
            role, chain = styles.describe(para)
            order.append(role)
            headings += int(role == "heading")
            props = styles.inherited(para, "p", chain)
            collect.add(role + "_align", first(props, "jc") or "left")
            after = first(props, "spacing", "after")
            if after and after.isdigit():
                collect.add(role + "_after", int(after) / 20)
            for run in para.findall("w:r", NS):
                if run.find("w:t", NS) is None:
                    continue
                for k, value in run_values(styles.inherited(run, "r", chain)).items():
                    collect.add(role + "_" + k, value)
        for node in root.iter(tag("w:pgMar")):
            for k in MARGINS:
                value = node.get(tag("w:" + k))
                if value and value.isdigit():
                    collect.add("margin_" + k, int(value) / 20)
        if order:
            collect.add("block_order", role_path(order, collapse=True))
        collect.add("headings", headings)
        collect.add("tables", sum(1 for _ in root.iter(tag("w:tbl"))))
        invariant = (
            doc.stable_parts({DOC}),
            tuple(text),
            tuple((n.tag, n.text) for n in root.iter() if n.text and n.text.strip()),
        )
        return Observation(collect.values(), "\n".join(text), invariant)

    def rewrite(self, source: Source, goals: dict) -> bytes:
        base = self.observe(source).values
        doc, root, styles = self._open(source)
        for para in root.iter(tag("w:p")):
            role, chain = styles.describe(para)
            if not any((n.text or "").strip() for n in para.iter(tag("w:t"))):
                continue
            set_para(para, role, goals)
            for run in para.findall("w:r", NS):
                if run.find("w:t", NS) is None or run.find("w:fldChar", NS) is not None:
                    continue
                current = run_values(styles.inherited(run, "r", chain))
                changes = {}
                for key, value in current.items():
                    name = role + "_" + key
                    if name in goals and (value is None or name not in base or value == base[name]):
                        changes[key] = goals[name]
                set_run(run, changes)
        for node in root.iter(tag("w:pgMar")):
            for k in MARGINS:
                if "margin_" + k in goals:
                    node.set(tag("w:" + k), str(round(goals["margin_" + k] * 20)))
        return doc.save({DOC})
