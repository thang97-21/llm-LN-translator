"""
Parallel-prep output assembly — merges Phase 1's Pro root fragment and Phase
2's 13 Flash block fragments into one context.xml tree, in place of the
unified path's single "echo the whole document back" response.

Each model response is expected to be one or more bare top-level XML
elements (no document wrapper) — see block_prompts.py's OUTPUT_CONTRACT
text, which is what asks the model to return exactly that shape.
"""

from __future__ import annotations

from typing import Dict, Iterable, List
from xml.etree import ElementTree as ET

from src.utility.prep.agent import _strip_fences  # same de-fencing the unified path uses
from src.utility.prep.block_prompts import PRO_BLOCKS


class AssemblyError(RuntimeError):
    """Raised when a model response can't be parsed into the expected block(s)."""


def parse_fragment(raw_text: str, expected_tags: Iterable[str]) -> Dict[str, ET.Element]:
    """Parse a response expected to contain one or more bare top-level elements.

    Wraps in a synthetic root since a multi-element fragment (e.g. Phase 1's
    character_roster + name_map) isn't valid XML on its own.
    """
    stripped = _strip_fences(raw_text)
    try:
        root = ET.fromstring(f"<_root>{stripped}</_root>")
    except ET.ParseError as exc:
        raise AssemblyError(
            f"malformed XML fragment ({exc}) — expected {list(expected_tags)}. "
            f"Response started with: {stripped[:300]!r}"
        ) from exc

    found = {child.tag: child for child in root}
    missing = [tag for tag in expected_tags if tag not in found]
    if missing:
        raise AssemblyError(
            f"expected block(s) {missing} not found in response — got {list(found)}. "
            f"Response started with: {stripped[:300]!r}"
        )
    return found


def _replace_block(root: ET.Element, tag: str, new_el: ET.Element) -> None:
    """Swap the existing <tag> child for new_el, preserving its position in
    document order (falls back to appending if the barebone never had it —
    true for chapter_titles_en, which prep creates fresh)."""
    for index, child in enumerate(root):
        if child.tag == tag:
            root.remove(child)
            root.insert(index, new_el)
            return
    root.append(new_el)


def assemble_context_xml(
    existing_context_xml: str,
    pro_raw: str,
    flash_fragments_raw: Dict[str, str],
) -> ET.Element:
    """Merge the barebone context.xml with Phase 1's Pro fragment and Phase
    2's per-block Flash fragments. Raises AssemblyError on any malformed or
    missing block — the caller decides whether that's fatal or a fallback
    trigger, this function never silently drops a block."""
    root = ET.fromstring(existing_context_xml)

    pro_fragments = parse_fragment(pro_raw, PRO_BLOCKS)
    for tag, el in pro_fragments.items():
        _replace_block(root, tag, el)

    for block_name, raw in flash_fragments_raw.items():
        parsed = parse_fragment(raw, (block_name,))
        _replace_block(root, block_name, parsed[block_name])

    return root


_UNNAMED_NARRATORS = {"third_person", "uncertain", "obscured"}


def validate_cross_block_consistency(root: ET.Element, chapter_ids: Iterable[str] = ()) -> List[str]:
    """Check that prep's blocks agree with each other. Saved in the manifest and
    the receipt. Never fatal: a warning is a place to look, not a reason to
    discard a paid run."""
    warnings: List[str] = []
    cast = {c.get("canonical_name") for c in root.iterfind("character_roster/character")} - {None, ""}
    modes = {
        f.get("character"): {m.get("id") for m in f.iterfind("mode")}
        for f in root.iterfind("voice_fingerprints/fingerprint")
    }

    seen: Dict[str, str] = {}
    for entry in root.iterfind("name_map/entry"):
        jp, en = entry.get("jp") or "", entry.get("en") or ""
        if jp in seen:
            warnings.append(f"name_map: {jp} is written twice ({seen[jp]} / {en})")
        seen.setdefault(jp, en)

    for name in modes:
        if cast and name not in cast:
            warnings.append(f"voice_fingerprints: character '{name}' not found in character_roster")

    planned = set()
    for chapter in root.iterfind("chapter_plan/chapter"):
        where = f"chapter_plan[{chapter.get('id')}]"
        planned.add(chapter.get("id"))
        for tag in dict.fromkeys(child.tag for child in chapter):
            if tag not in ("cast", "section", "signal"):
                warnings.append(f"{where}: nothing reads <{tag}>, so its content is lost")
        for row in chapter.iterfind("cast"):
            name, mode = row.get("name"), row.get("mode")
            if cast and name not in cast:
                warnings.append(f"{where}: cast '{name}' not in character_roster")
            elif mode and mode not in modes.get(name, ()):
                warnings.append(f"{where}: '{name}' has no '{mode}' mode in voice_fingerprints")
        narrators = [section.get("narrator") for section in chapter.iterfind("section")]
        for name in dict.fromkeys(narrators):
            if cast and name not in cast | _UNNAMED_NARRATORS:
                warnings.append(f"{where}: narrator '{name}' not in character_roster")
        changes = any(a != b for a, b in zip(narrators, narrators[1:]))
        if changes != any(s.get("name") == "pov_shift" for s in chapter.iterfind("signal")):
            warnings.append(
                f"{where}: narrators {'change' if changes else 'never change'}, but pov_shift is "
                f"{'missing' if changes else 'set'}"
            )
    warnings.extend(
        f"chapter_plan: no entry for {chapter_id}" for chapter_id in chapter_ids if chapter_id not in planned
    )
    return warnings
