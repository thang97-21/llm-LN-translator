"""Give schema 2.0 context files the 1.0 shape that today's readers expect.

A bridge, to be deleted once every route reads 2.0 itself. See
docs/context-xml-bridge-plan.md. context.xml keeps one copy of each fact; the
old keys exist only in the text returned here, so the model never sees both.
Do not change the output while a 2.0 volume is mid-run: this text is that
volume's cached system prompt.
"""

from __future__ import annotations

import copy
import logging
import re
from typing import List, Optional
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

_VERSION_RE = re.compile(r"""<mtls_project_context\b[^>]*\bschema_version=["']([^"']+)["']""")
_RATES = {"held": "0.25", "mixed": "0.45", "open": "0.8"}  # as the prep prompt defines them


def legacy_view(context_xml: Optional[str]) -> Optional[str]:
    """Return 1.0 text for a 2.0 document; return a 1.0 document untouched.

    A malformed document also comes back untouched: each reader already has its
    own way to degrade or fail on one. An unknown version raises ValueError.
    """
    match = _VERSION_RE.search(context_xml or "")
    if match is None or match.group(1) == "1.0":
        return context_xml
    if match.group(1) != "2.0":
        raise ValueError(f"context.xml schema_version {match.group(1)} is not supported")
    try:
        root = ET.fromstring(context_xml)
    except ET.ParseError as exc:
        logger.warning("[CONTEXT-VIEW] context.xml 2.0 does not parse: %s", exc)
        return context_xml
    out = ET.Element(root.tag, {**root.attrib, "schema_version": "1.0"})
    for block in root:
        if block.tag == "chapter_plan":
            out.extend(_chapter_blocks(block))
        elif block.tag == "name_map":
            out.extend(_term_blocks(block))
        elif block.tag == "voice_fingerprints":
            out.append(_with_rates(block))
        elif block.tag == "ateji_ledger":
            out.append(_without_ordinary(block))
        else:
            out.append(copy.deepcopy(block))
    ET.indent(out, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(out, encoding="unicode")


def _pick(element: ET.Element, *names: str) -> dict:
    return {name: element.get(name) for name in names if element.get(name)}


def _chapter_blocks(plan: ET.Element) -> List[ET.Element]:
    scenes, eps, signals = (
        ET.Element(tag) for tag in ("scene_plans", "eps_signals", "chapter_signals")
    )
    for chapter in plan.iterfind("chapter"):
        scene_ch, eps_ch, signal_ch = (
            ET.SubElement(block, "chapter", _pick(chapter, "id")) for block in (scenes, eps, signals)
        )
        for section in chapter.iterfind("section"):
            ET.SubElement(signal_ch, "narration", {
                "section": section.get("n", ""), **_pick(section, "narrator", "starts")})
            for scene in section.iterfind("scene"):
                old = ET.SubElement(scene_ch, "scene", _pick(scene, "id", "beat", "eps_band"))
                ET.SubElement(old, "emotional_arc").text = scene.text
                ET.SubElement(old, "target_rhythm").text = scene.get("rhythm")
        signal_ch.extend(copy.deepcopy(item) for item in chapter.iterfind("signal"))
        for cast in chapter.iterfind("cast"):
            if cast.get("band"):
                ET.SubElement(eps_ch, "character", _pick(cast, "name", "eps", "band"))
            profile = "; ".join(filter(None, (cast.get("mode"), cast.get("note"))))
            if profile:
                ET.SubElement(signal_ch, "speaker", {**_pick(cast, "name"), "voice_profile": profile})
    return [scenes, eps, signals]


def _term_blocks(block: ET.Element) -> List[ET.Element]:
    names, glossary = ET.Element("name_map"), ET.Element("cultural_glossary")
    for entry in block.iterfind("entry"):
        note = (entry.text or "").strip()
        if entry.get("kind") != "term":
            ET.SubElement(names, "entry", _pick(entry, "jp", "en"))
        if entry.get("kind") == "term" or note:
            ET.SubElement(glossary, "term", {
                "jp": entry.get("jp", ""), "target": entry.get("en", ""),
                "rule": entry.get("rule", "translate")}).text = note
    return [names, glossary]


def _without_ordinary(block: ET.Element) -> ET.Element:
    """Drop the ruby prep sorted out as ordinary: proof for our check, noise to a translator."""
    block = copy.deepcopy(block)
    for item in block.findall("ordinary"):
        block.remove(item)
    return block


def _with_rates(block: ET.Element) -> ET.Element:
    block = copy.deepcopy(block)
    for fingerprint in block.iterfind("fingerprint"):
        modes = {mode.get("id"): mode.get("contraction", "") for mode in fingerprint.iterfind("mode")}
        # A narrator who never speaks has no speech mode; narration is their voice.
        rate = _RATES.get(modes.get("speech") or modes.get("narration", ""))
        if rate and fingerprint.find("contraction_rate") is None:
            fingerprint.insert(1, ET.Element("contraction_rate", {"value": rate}))
    return block
