"""Read selected OOXML parts without expansion to disk, then patch the target in place in memory."""

from __future__ import annotations

import io
import re
from collections import defaultdict
from zipfile import BadZipFile, ZipFile

from ..io import fingerprint
from ..model import StyleError, choice, color, metric

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
FONTS = (
    "Arial",
    "Arial Black",
    "Helvetica",
    "Times New Roman",
    "Calibri",
    "Calibri Light",
    "Aptos",
    "Aptos Display",
    "Cambria",
    "Georgia",
    "Consolas",
    "Courier New",
    "Verdana",
    "Tahoma",
    "Segoe UI",
    "Garamond",
    "Trebuchet MS",
    "Century Gothic",
    "Inter",
    "Roboto",
    "SimSun",
    "SimHei",
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "KaiTi",
    "FangSong",
    "微软雅黑",
    "宋体",
    "黑体",
    "楷体",
    "仿宋",
    "等线",
    "思源黑体",
    "思源宋体",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Noto Serif CJK SC",
    "DengXian",
)
LIMIT = 96 * 1024 * 1024


def tag(prefix_name: str) -> str:
    prefix, local = prefix_name.split(":")
    return f"{{{NS[prefix]}}}{local}"


def part_xml(data, label="Office"):
    try:
        from lxml import etree
    except ImportError as exc:
        raise StyleError(f"{label} support needs lxml. Install it with pip install lxml") from exc
    try:
        parser = etree.XMLParser(
            load_dtd=False, resolve_entities=False, no_network=True, huge_tree=False
        )
        root = etree.fromstring(data, parser)
        if root.getroottree().docinfo.doctype:
            raise StyleError(f"{label} XML with a DOCTYPE is unsupported")
        return root
    except etree.XMLSyntaxError as exc:
        raise StyleError(f"Invalid {label} XML part") from exc


def serialize(root):
    from lxml import etree

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


class Package:
    def __init__(self, data: bytes, required: str):
        try:
            with ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                names = set(z.namelist())
                if len(infos) > 5000 or sum(p.file_size for p in infos) > LIMIT:
                    raise StyleError("Office package exceeds 5000 parts or 96 MiB expanded")
                if (
                    len(names) != len(infos)
                    or required not in names
                    or "[Content_Types].xml" not in names
                ):
                    raise StyleError("Missing or duplicate OOXML package parts")
                if any(
                    name.lower().endswith("vbaproject.bin") or name.startswith("_xmlsignatures/")
                    for name in names
                ):
                    raise StyleError("Signed or macro-enabled files are not supported")
                self.infos = infos
                remaining = LIMIT
                parts = {}
                for info in infos:
                    with z.open(info) as stream:
                        chunk = stream.read(remaining + 1)
                    if len(chunk) > remaining:
                        raise StyleError("Office package exceeds 5000 parts or 96 MiB expanded")
                    remaining -= len(chunk)
                    parts[info.filename] = chunk
                self.parts = parts
                self.comment = z.comment
        except (BadZipFile, RuntimeError, NotImplementedError, EOFError) as exc:
            raise StyleError("Expected an unencrypted Office Open XML package") from exc
        self.xml = {}

    def root(self, name):
        if name not in self.parts:
            raise StyleError("Missing OOXML part")
        if name not in self.xml:
            self.xml[name] = part_xml(self.parts[name])
        return self.xml[name]

    def stable_parts(self, edited):
        return tuple(
            (key, fingerprint(value)) for key, value in self.parts.items() if key not in edited
        )

    def save(self, edited):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as out:
            out.comment = self.comment
            for item in self.infos:
                name = item.filename
                out.writestr(
                    item, serialize(self.xml[name]) if name in edited else self.parts[name]
                )
        return stream.getvalue()


def ensure(parent, key, order=()):
    """Insert in schema order when creating an absent property."""
    name = tag(key)
    node = parent.find(name)
    if node is None:
        node = parent.makeelement(name)
        ordered = [tag(k) for k in order]
        after = ordered[ordered.index(name) + 1 :] if name in ordered else []
        index = next((i for i, c in enumerate(parent) if c.tag in after), len(parent))
        parent.insert(index, node)
    return node


def rgb(value):
    if isinstance(value, str) and re.fullmatch("[a-fA-F0-9]{6}", value):
        return "#" + value.lower()
    return None


def type_features(roles, alignments):
    features = {}
    for role in roles:
        features.update(
            {
                role + "_size": metric(
                    "typography", role + " font (pt)", 1, 18, low=5, high=150, step=0.5, auto=True
                ),
                role + "_font": choice("typography", role + " font family", 35, FONTS, auto=True),
                role + "_bold": choice(
                    "typography", role + " emphasis", 45, ("yes", "no"), auto=True
                ),
                role + "_color": color(role + " text"),
                role + "_align": choice("layout", role + " alignment", 45, alignments, auto=True),
            }
        )
    return features


class Collector:
    def __init__(self, features):
        self.features = features
        self.samples = defaultdict(list)

    def add(self, name, value):
        f = self.features[name]
        if value is None:
            return
        if f.kind == "number":
            if not f.low <= value <= f.high:
                return
            value = f.quantize(value)
        elif f.kind == "choice" and value not in f.choices:
            return
        self.samples[name].append(value)

    def values(self):
        return {k: self.features[k].aggregate(v)["value"] for k, v in self.samples.items()}
