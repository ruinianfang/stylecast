"""Top-level DrawingML text roles and normalized, collision-checked slide geometry."""

from __future__ import annotations

import itertools
import posixpath
import re
from dataclasses import dataclass, field

from ..model import Adapter, Observation, Source, StyleError, color, metric, sequence
from ..patterns import role_path
from .ooxml import FONTS, NS, Collector, Package, ensure, rgb, tag, type_features

PRESENTATION = "ppt/presentation.xml"
SLIDE = re.compile(r"ppt/slides/slide([0-9]+)\.xml")
ROLES = ("title", "body")
GEOMETRY_ROLES = (*ROLES, "rule")
DIMS = ("x", "y", "width", "height")
FILL_NAMES = ("a:noFill", "a:solidFill", "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill")
DEFAULT_CLRMAP = {
    "bg1": "lt1",
    "tx1": "dk1",
    "bg2": "lt2",
    "tx2": "dk2",
    "accent1": "accent1",
    "accent2": "accent2",
    "accent3": "accent3",
    "accent4": "accent4",
    "accent5": "accent5",
    "accent6": "accent6",
    "hlink": "hlink",
    "folHlink": "folHlink",
}
DEFAULT_COLORS = {"dk1": "#000000", "lt1": "#ffffff", "dk2": "#1f497d", "lt2": "#eeece1"}


@dataclass
class Theme:
    colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COLORS))
    clrmap: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_CLRMAP))
    fonts: dict[str, str] = field(default_factory=dict)
    role_rpr: dict[str, object] = field(default_factory=dict)
    master_bg: object = None

    def resolve_scheme(self, name: str | None) -> str | None:
        if not name:
            return None
        mapped = self.clrmap.get(name, name)
        return self.colors.get(mapped)

    def resolve_font(self, typeface: str | None) -> str | None:
        if not typeface:
            return None
        return self.fonts.get(typeface, typeface)


def _rel_targets(doc: Package, part: str, suffix: str) -> list[str]:
    rels_part = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if rels_part not in doc.parts:
        return []
    base = posixpath.dirname(part)
    found = []
    for rel in doc.root(rels_part):
        if rel.get("TargetMode", "Internal") != "Internal":
            continue
        if not (rel.get("Type") or "").endswith(suffix):
            continue
        target = rel.get("Target", "")
        if not target:
            continue
        resolved = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(base, target))
        )
        if not resolved.startswith("..") and resolved in doc.parts:
            found.append(resolved)
    return found


def load_theme(doc: Package) -> Theme:
    theme = Theme()
    masters = _rel_targets(doc, PRESENTATION, "/slideMaster")
    if not masters and "ppt/slideMasters/slideMaster1.xml" in doc.parts:
        masters = ["ppt/slideMasters/slideMaster1.xml"]
    theme_parts: list[str] = []
    if masters:
        master = doc.root(masters[0])
        cmap = master.find("p:clrMap", NS)
        if cmap is not None:
            for k, v in cmap.attrib.items():
                if k in DEFAULT_CLRMAP and v:
                    theme.clrmap[k] = v
        theme.master_bg = master.find("p:cSld/p:bg", NS)
        for role_name, style_tag in (("title", "p:titleStyle"), ("body", "p:bodyStyle")):
            node = master.find(f"p:txStyles/{style_tag}/a:lvl1pPr/a:defRPr", NS)
            if node is not None:
                theme.role_rpr[role_name] = node
        theme_parts = _rel_targets(doc, masters[0], "/theme")
    if not theme_parts and "ppt/theme/theme1.xml" in doc.parts:
        theme_parts = ["ppt/theme/theme1.xml"]
    if theme_parts:
        root = doc.root(theme_parts[0])
        scheme = root.find("a:themeElements/a:clrScheme", NS)
        if scheme is not None:
            for child in scheme:
                local = child.tag.split("}")[-1]
                srgb = child.find("a:srgbClr", NS)
                sysc = child.find("a:sysClr", NS)
                val = (
                    rgb(srgb.get("val"))
                    if srgb is not None
                    else (rgb(sysc.get("lastClr")) if sysc is not None else None)
                )
                if val:
                    theme.colors[local] = val
        fscheme = root.find("a:themeElements/a:fontScheme", NS)
        if fscheme is not None:
            for prefix, group in (("+mj", "a:majorFont"), ("+mn", "a:minorFont")):
                node = fscheme.find(group, NS)
                if node is None:
                    continue
                for suffix, key in (("-lt", "a:latin"), ("-ea", "a:ea")):
                    font_el = node.find(key, NS)
                    if font_el is not None and font_el.get("typeface"):
                        theme.fonts[prefix + suffix] = font_el.get("typeface")
    return theme


RUN_ORDER = (
    "a:ln",
    *FILL_NAMES,
    "a:effectLst",
    "a:effectDag",
    "a:highlight",
    "a:uLnTx",
    "a:uLn",
    "a:uFillTx",
    "a:uFill",
    "a:latin",
    "a:ea",
    "a:cs",
    "a:sym",
    "a:hlinkClick",
    "a:hlinkMouseOver",
    "a:extLst",
)


def open_deck(source):
    doc = Package(source.data, PRESENTATION)
    main = doc.root(PRESENTATION)
    size = main.find("p:sldSz", NS)
    if size is None:
        raise StyleError("Presentation has no canvas size")
    w, h = int(size.get("cx", "0")), int(size.get("cy", "0"))
    # Slide filenames need not follow the order in which the slides are shown.
    # Resolve only local presentation slide relationships inside this package.
    links = {}
    for rel in doc.root("ppt/_rels/presentation.xml.rels"):
        if rel.get("Type") != NS["r"] + "/slide":
            continue
        key, location = rel.get("Id"), rel.get("Target", "")
        name = location[1:] if location.startswith("/") else "ppt/" + location
        if (
            not key
            or key in links
            or rel.get("TargetMode", "Internal") != "Internal"
            or not SLIDE.fullmatch(name)
            or name not in doc.parts
        ):
            raise StyleError("Invalid slide relationship")
        links[key] = name
    pages = []
    for slide in main.findall("p:sldIdLst/p:sldId", NS):
        key = slide.get(tag("r:id"))
        if key not in links:
            raise StyleError("Unresolved presentation slide")
        pages.append(links[key])
    if len(set(pages)) != len(pages):
        raise StyleError("Duplicate presentation slide")
    if not pages or min(w, h) <= 0:
        raise StyleError("Expected a presentation with slides and positive canvas dimensions")
    return doc, pages, (w, h)


def _only_alpha(node) -> bool:
    return all(child.tag == tag("a:alpha") for child in node)


def _color_from_container(container, theme: Theme | None = None):
    if container is None:
        return None
    srgb = container.find("a:srgbClr", NS)
    if srgb is not None and _only_alpha(srgb):
        return rgb(srgb.get("val"))
    scheme = container.find("a:schemeClr", NS)
    if scheme is not None and theme is not None and _only_alpha(scheme):
        return theme.resolve_scheme(scheme.get("val"))
    return None


def explicit_rgb(parent, theme: Theme | None = None):
    if parent is not None:
        return _color_from_container(parent.find("a:solidFill", NS), theme)
    return None


def bg_rgb(bg_node, theme: Theme | None = None):
    if bg_node is None:
        return None
    color_val = explicit_rgb(bg_node.find("p:bgPr", NS), theme)
    if color_val is not None:
        return color_val
    return _color_from_container(bg_node.find("p:bgRef", NS), theme)


def set_rgb(parent, value, order=RUN_ORDER):
    if any(parent.find(key, NS) is not None for key in FILL_NAMES if key != "a:solidFill"):
        return
    fill = ensure(parent, "a:solidFill", order)
    alphas = []
    if len(fill):
        first_color = fill[0]
        if first_color.tag not in {tag("a:srgbClr"), tag("a:schemeClr")} or not _only_alpha(
            first_color
        ):
            return
        alphas = [child for child in first_color if child.tag == tag("a:alpha")]
    for child in list(fill):
        fill.remove(child)
    srgb = ensure(fill, "a:srgbClr")
    srgb.set("val", value[1:].upper())
    for alpha in alphas:
        srgb.append(alpha)


def box(shape):
    xf = shape.find("p:spPr/a:xfrm", NS)
    if xf is None:
        xf = shape.find("p:xfrm", NS)
    if xf is None:
        return None
    off = xf.find("a:off", NS)
    ext = xf.find("a:ext", NS)
    if off is None or ext is None:
        return None
    return tuple(
        int(node.get(k, "0")) for node, k in ((off, "x"), (off, "y"), (ext, "cx"), (ext, "cy"))
    )


def set_box(shape, coords):
    xf = shape.find("p:spPr/a:xfrm", NS)
    off = xf.find("a:off", NS)
    ext = xf.find("a:ext", NS)
    off.set("x", str(coords[0]))
    off.set("y", str(coords[1]))
    ext.set("cx", str(coords[2]))
    ext.set("cy", str(coords[3]))


def coverage(left, right):
    x, y, w, h = left
    a, b, c, d = right
    area = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return area / max(1, min(w * h, c * d))


def text_shapes(root):
    shapes = []
    for shape in root.findall("p:cSld/p:spTree/p:sp", NS):
        if not "".join(t.text or "" for t in shape.findall("p:txBody//a:t", NS)).strip():
            continue
        ph = shape.find("p:nvSpPr/p:nvPr/p:ph", NS)
        if ph is not None and ph.get("type") in ("sldNum", "ftr", "dt", "hdr"):
            continue
        shapes.append(shape)
    return shapes


def classify(root):
    shapes = text_shapes(root)
    titles = [
        s
        for s in shapes
        if s.find("p:nvSpPr/p:nvPr/p:ph", NS) is not None
        and s.find("p:nvSpPr/p:nvPr/p:ph", NS).get("type") in ("title", "ctrTitle")
    ]
    if not titles and shapes:
        # For freeform decks the highest top-level text box is a title candidate.
        positioned = [s for s in shapes if box(s)]
        titles = [min(positioned, key=lambda s: box(s)[1])] if positioned else []
    return {"title": titles, "body": [s for s in shapes if s not in titles]}


def rules(root, canvas):
    """Only narrow, empty, solid rectangles in the top margin are ornament candidates."""
    result = []
    for shape in root.findall("p:cSld/p:spTree/p:sp", NS):
        geom = shape.find("p:spPr/a:prstGeom", NS)
        if geom is None or geom.get("prst") != "rect" or shape.findall(".//a:t", NS):
            continue
        coords = box(shape)
        if not coords or not explicit_rgb(shape.find("p:spPr", NS)):
            continue
        x, y, w, h = coords
        if 0 <= y < canvas[1] * 0.18 and 0 < h < canvas[1] * 0.025 and w >= 6 * h and x >= 0:
            result.append(shape)
    return result


def run_style(run, para, shape=None, role: str | None = None, theme: Theme | None = None):
    props = run.find("a:rPr", NS)
    defaults = para.find("a:pPr/a:defRPr", NS)
    lst_default = (
        shape.find("p:txBody/a:lstStyle/a:lvl1pPr/a:defRPr", NS) if shape is not None else None
    )
    master_default = theme.role_rpr.get(role) if (theme is not None and role) else None
    sources = [v for v in (props, defaults, lst_default, master_default) if v is not None]
    sizes = [s.get("sz") for s in sources if s.get("sz", "").isdigit()]
    bold = next((s.get("b") for s in sources if "b" in s.attrib), None)
    fonts = [
        theme.resolve_font(node.get("typeface")) if theme is not None else node.get("typeface")
        for s in sources
        for k in ("a:latin", "a:ea")
        if (node := s.find(k, NS)) is not None
    ]
    colors = [c for s in sources if (c := explicit_rgb(s, theme))]
    return {
        "size": int(sizes[0]) / 100 if sizes else None,
        "font": next((f for f in fonts if f in FONTS), None),
        "bold": ("yes" if bold in ("true", "1") else "no") if bold is not None else None,
        "color": colors[0] if colors else None,
    }


def edit_run(run, values):
    if not values:
        return
    props = ensure(run, "a:rPr", ("a:rPr", "a:t"))
    if "size" in values:
        props.set("sz", str(round(values["size"] * 100)))
    if "bold" in values:
        props.set("b", "1" if values["bold"] == "yes" else "0")
    if "font" in values:
        for k in ("a:latin", "a:ea"):
            ensure(props, k, RUN_ORDER).set("typeface", values["font"])
    if "color" in values:
        set_rgb(props, values["color"])


def move_boxes(root, roles, canvas, goals):
    before = {}
    for shape in root.findall("p:cSld/p:spTree/*", NS):
        if shape.tag not in {tag("p:sp"), tag("p:pic"), tag("p:graphicFrame"), tag("p:grpSp")}:
            continue
        rect = box(shape)
        if rect is None or shape.tag == tag("p:grpSp"):
            # Placeholder positions inherited from the master need visual review.
            return
        before[shape] = rect
    after = before.copy()
    for role, shapes in roles.items():
        if len(shapes) != 1 or shapes[0] not in before:
            continue
        s = shapes[0]
        values = list(before[s])
        for i, prop in enumerate(DIMS):
            k = role + "_" + prop
            if k in goals:
                values[i] = round(goals[k] * canvas[i % 2] / 100)
        x, y, w, h = values
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > canvas[0] or y + h > canvas[1]:
            return
        after[s] = tuple(values)
    for left, right in itertools.combinations(before, 2):
        if before[left] == after[left] and before[right] == after[right]:
            continue
        if coverage(after[left], after[right]) > coverage(before[left], before[right]) + 0.005:
            return
    for shape, coords in after.items():
        if coords != before[shape]:
            set_box(shape, coords)


def page_type(root, roles):
    if root.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart") is not None:
        return "chart"
    if root.find(".//a:tbl", NS) is not None:
        return "table"
    if root.find(".//p:pic", NS) is not None:
        return "image"
    if len(roles["body"]) > 1:
        return "panels"
    if roles["body"]:
        return "text"
    return "title" if roles["title"] else "other"


class PowerPoint(Adapter):
    domain, format, extensions = "slides", "pptx", (".pptx",)
    features = {
        **type_features(ROLES, ("l", "r", "ctr", "just", "dist", "thaiDist", "justLow")),
        "background": color("Explicit solid slide background"),
        "rule_color": color("Top horizontal rule color", 12),
        **{
            role + "_" + k: metric(
                "layout", f"{role} {k} (% of canvas)", 40, 35, high=100, step=0.1, auto=True
            )
            for role in GEOMETRY_ROLES
            for k in DIMS
        },
        "text_boxes": metric("structure", "Median top-level text boxes per page", 30, 6, high=5000),
        "page_order": sequence(
            "structure",
            "Slide types in presentation order",
            60,
            ("title", "text", "panels", "chart", "table", "image", "other"),
        ),
        "slides": metric("structure", "Slide count", 75, 8, high=5000),
        "images": metric("structure", "Median pictures per slide", 60, 4, high=5000),
    }

    def observe(self, source: Source) -> Observation:
        doc, pages, canvas = open_deck(source)
        theme = load_theme(doc)
        collector = Collector(self.features)
        collector.add("slides", len(pages))
        texts = []
        page_roles = []
        notes = set()
        for page in pages:
            root = doc.root(page)
            if root.tag != tag("p:sld") or root.find("p:cSld/p:spTree", NS) is None:
                raise StyleError("Invalid PresentationML slide")
            texts.append(tuple(t.text or "" for t in root.iter(tag("a:t"))))
            slide_bg = bg_rgb(root.find("p:cSld/p:bg", NS), theme)
            if slide_bg is None:
                for layout_part in _rel_targets(doc, page, "/slideLayout"):
                    slide_bg = bg_rgb(doc.root(layout_part).find("p:cSld/p:bg", NS), theme)
                    if slide_bg is not None:
                        break
            if slide_bg is None:
                slide_bg = bg_rgb(theme.master_bg, theme)
            collector.add("background", slide_bg)
            roles = classify(root)
            page_roles.append(page_type(root, roles))
            collector.add("text_boxes", sum(map(len, roles.values())))
            collector.add("images", len(root.findall(".//p:pic", NS)))
            roles["rule"] = rules(root, canvas)
            for rule in roles["rule"]:
                collector.add("rule_color", explicit_rgb(rule.find("p:spPr", NS), theme))
            for role, shapes in roles.items():
                if len(shapes) > 1:
                    notes.add("Multiple boxes in a role: geometry left unchanged for that role.")
                for shape in shapes:
                    coords = box(shape)
                    if len(shapes) == 1 and coords is not None:
                        for i, d in enumerate(DIMS):
                            collector.add(role + "_" + d, coords[i] * 100 / canvas[i % 2])
                    if role == "rule":
                        continue
                    if coords is None:
                        notes.add("Inherited placeholder geometry requires visual review.")
                    for para in shape.findall("p:txBody/a:p", NS):
                        pp = para.find("a:pPr", NS)
                        if pp is not None:
                            collector.add(role + "_align", pp.get("algn"))
                        for run in para.findall("a:r", NS):
                            for k, value in run_style(run, para, shape, role, theme).items():
                                collector.add(role + "_" + k, value)
        collector.add("page_order", role_path(page_roles))
        text = "\n".join("\n".join(page) for page in texts)
        return Observation(
            collector.values(),
            text,
            (doc.stable_parts(set(pages)), tuple(texts)),
            tuple(sorted(notes)),
        )

    def rewrite(self, source: Source, goals: dict) -> bytes:
        base = self.observe(source).values
        doc, pages, canvas = open_deck(source)
        theme = load_theme(doc)
        for page in pages:
            root = doc.root(page)
            roles = classify(root)
            ornaments = rules(root, canvas)
            if any(role + "_" + k in goals for role in GEOMETRY_ROLES for k in DIMS):
                move_boxes(root, {**roles, "rule": ornaments}, canvas, goals)
            if "rule_color" in goals:
                for rule in ornaments:
                    set_rgb(rule.find("p:spPr", NS), goals["rule_color"])
            if "background" in goals:
                slide = root.find("p:cSld", NS)
                bg = ensure(slide, "p:bg", ("p:bg", "p:spTree"))
                bg_ref = bg.find("p:bgRef", NS)
                if bg_ref is not None:
                    bg.remove(bg_ref)
                props = ensure(bg, "p:bgPr")
                set_rgb(props, goals["background"], (*FILL_NAMES, "a:effectLst", "a:effectDag"))
            for role, shapes in roles.items():
                align = goals.get(role + "_align")
                for shape in shapes:
                    for para in shape.findall("p:txBody/a:p", NS):
                        if align is not None:
                            props = ensure(
                                para, "a:pPr", ("a:pPr", "a:r", "a:br", "a:fld", "a:endParaRPr")
                            )
                            props.set("algn", align)
                        for run in para.findall("a:r", NS):
                            if run.find("a:rPr/a:hlinkClick", NS) is not None:
                                continue
                            changes = {}
                            for key, value in run_style(run, para, shape, role, theme).items():
                                name = role + "_" + key
                                if name in goals and (
                                    value is None or name not in base or base[name] == value
                                ):
                                    changes[key] = goals[name]
                            edit_run(run, changes)
        return doc.save(set(pages))
