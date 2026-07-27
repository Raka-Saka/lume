from __future__ import annotations

from pathlib import Path

from .edits import Edits

XMP_NS = "https://nikonb.local/ns/1.0/"
XMP_TEMPLATE = (
    "<?xpacket begin=\"﻿\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>\n"
    "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\">\n"
    "  <rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">\n"
    "    <rdf:Description rdf:about=\"\" xmlns:nikonb=\"{ns}\">\n"
    "      <nikonb:edits>{payload}</nikonb:edits>\n"
    "    </rdf:Description>\n"
    "  </rdf:RDF>\n"
    "</x:xmpmeta>\n"
    "<?xpacket end=\"w\"?>\n"
)


def sidecar_path(raw_path: Path) -> Path:
    return raw_path.with_suffix(raw_path.suffix + ".xmp")


def _xml_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def write(raw_path: Path, edits: Edits) -> None:
    payload = _xml_escape(edits.to_json())
    sidecar_path(raw_path).write_text(
        XMP_TEMPLATE.format(ns=XMP_NS, payload=payload),
        encoding="utf-8",
    )


def read(raw_path: Path) -> Edits | None:
    p = sidecar_path(raw_path)
    if not p.exists():
        return None
    import xml.etree.ElementTree as ET

    try:
        tree = ET.parse(p)
    except Exception:
        return None
    el = tree.find(".//{%s}edits" % XMP_NS)
    if el is None or el.text is None:
        return None
    return Edits.from_json(el.text)
