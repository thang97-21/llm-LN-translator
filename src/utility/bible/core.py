"""Series bible core: turn one volume's context.xml into the three bible files.

Standard library only, and no import from the rest of the client: the
bible-builder skill ships an identical copy as scripts/bible_core.py, so that a
bible can be written where this repository is not installed.
tests/test_bible_writer.py fails when the two copies differ. Edit this one, then
copy it over.

One rule runs through every merge: the bible keeps what readers have already
seen. A volume adds what is new and fills in what is missing. Where it disagrees
with the bible, the bible stays and the difference goes into the receipt, for
someone who can read the published English to settle.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

BIBLE_FILES = ("term_lock", "verbatim_anchors", "series_pack")


class BibleError(RuntimeError):
    """Raised when the bible writer cannot proceed."""


# ── titles: how a sequel finds its bible ──────────────────────────────────

_EDITION_TAG_RE = re.compile(r"[【［\[][^】］\]]*(?:特典|特別版|電子|限定)[^】］\]]*[】］\]]")
_LABEL_TAG_RE = re.compile(r"[(（][^)）]*文庫[^)）]*[)）]")
# A volume marker ends the title or is set off from a subtitle by a space or a
# wave dash; a number inside the title itself (クラスで2番目) is neither.
_VOLUME_MARKER_RE = re.compile(
    r"^(?P<series>.+?)[\s　]*(?:第?(?P<number>[0-9０-９]{1,2})巻?|(?P<sign>[①-⑳]|[Ⅰ-Ⅻ]))(?:[\s　～〜~].*)?$"
)


def opf_title_jp(root: ET.Element) -> str:
    try:
        data = json.loads(root.findtext("opf_metadata") or "")
    except (json.JSONDecodeError, TypeError):
        return ""
    for key in ("dc_title_jp", "title", "dc:title"):
        if isinstance(data, dict) and data.get(key):
            return str(data[key]).strip()
    return ""


def _bare_title(title_jp: str) -> str:
    return _LABEL_TAG_RE.sub("", _EDITION_TAG_RE.sub("", title_jp or "")).strip()


def derive_series_title_jp(title_jp: str) -> str:
    """A volume's JP title without edition tags, label, volume number, or the
    subtitle that follows the number."""
    title = _bare_title(title_jp)
    match = _VOLUME_MARKER_RE.match(title)
    return match.group("series").strip() if match else title


def number_in_title(title_jp: str) -> Optional[int]:
    match = _VOLUME_MARKER_RE.match(_bare_title(title_jp))
    if not match:
        return None
    return int(match["number"]) if match["number"] else int(unicodedata.numeric(match["sign"]))


def title_key(title: str) -> str:
    """Comparison form: width-folded, with punctuation and spacing removed.
    Stores and hand-written bibles disagree on both."""
    title = re.sub(r"[【［][^】］]*[】］]", "", title or "")
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", title)).lower()


def find_series(bible_dir: Path, title_jp: str) -> Optional[str]:
    """The folder of the bible whose series_title_jp matches this volume's title."""
    if not title_jp or not bible_dir.exists():
        return None
    volume_key, series_key = title_key(title_jp), title_key(derive_series_title_jp(title_jp))
    for folder in sorted(bible_dir.iterdir()):
        try:
            pack = json.loads((folder / "series_pack.json").read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        pack_key = title_key(str(pack.get("series_title_jp") or ""))
        if pack_key and series_key and (pack_key in volume_key or pack_key.startswith(series_key)):
            return folder.name
    return None


# ── reading ───────────────────────────────────────────────────────────────

def _text(el: Optional[ET.Element]) -> str:
    return (el.text or "").strip() if el is not None else ""


def read_context(path: Path) -> ET.Element:
    """Parse a context.xml of schema 1.0 or 2.0. The merges below read both."""
    if not path.exists():
        raise BibleError(f"No context.xml at {path} — run prep first.")
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
    except ET.ParseError as exc:
        raise BibleError(f"{path} does not parse: {exc}") from exc
    if root.get("schema_version", "1.0") not in ("1.0", "2.0"):
        raise BibleError(f"{path} has schema_version {root.get('schema_version')}, which the bible writer cannot read.")
    return root


def load_bible(folder: Path) -> Dict[str, Dict[str, Any]]:
    """The three files, each {} when absent. A file that is there but cannot be
    read is an error: treating it as empty would write over the whole series."""
    docs: Dict[str, Dict[str, Any]] = {}
    for name in BIBLE_FILES:
        path = folder / f"{name}.json"
        try:
            docs[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (ValueError, OSError) as exc:
            raise BibleError(f"{path} cannot be read ({exc}). Repair or restore it; nothing was written.") from exc
        if not isinstance(docs[name], dict):
            raise BibleError(f"{path} does not hold a JSON object. Nothing was written.")
    return docs


def volume_title_jp(root: ET.Element) -> str:
    return _text(root.find("volume_identity/title_jp")) or opf_title_jp(root)


def resolve_volume_number(root: ET.Element, manifest: Dict[str, Any], pack: Dict[str, Any]) -> int:
    """This volume's number, or an error when nothing says it.

    A sequel taken for volume 1 replaces volume 1's titles, so a volume whose
    number is unknown must not default to 1 once the bible has a volume.
    """
    title = volume_title_jp(root)
    index = str((manifest.get("metadata") or {}).get("series_index") or "").strip()
    number: Optional[int] = None
    for value in (index, _text(root.find("volume_identity/volume_number"))):
        if re.fullmatch(r"\d+(?:\.0+)?", value):
            number = int(float(value))
            break
        if value and value == index:
            raise BibleError(f"The manifest calls this volume {value!r}, which is no number. Pass volume_number.")
    if number is None:
        number = number_in_title(title)
    recorded = pack.get("volume_titles_jp") or {}
    if number is None:
        same = [int(n) for n, known in recorded.items() if title and title_key(known) == title_key(title)]
        if not same and (recorded or pack.get("volumes_processed")):
            raise BibleError(
                f"Nothing says which volume {title!r} is, and this bible already has "
                f"volumes {pack.get('volumes_processed')}. Pass volume_number.")
        number = same[0] if same else 1
    known = recorded.get(str(number))
    if known and title and title_key(known) != title_key(title):
        raise BibleError(
            f"The bible has {known!r} as volume {number}, but this volume is {title!r}. "
            "Pass volume_number, also to confirm that the title was corrected.")
    return number


# ── merging ───────────────────────────────────────────────────────────────

def _same_wording(a: str, b: str) -> bool:
    return a.lower().removeprefix("the ") == b.lower().removeprefix("the ")


def _difference(jp: str, bible: str, volume: str) -> Dict[str, str]:
    return {"jp": jp, "bible": bible, "volume": volume}


def merge_names(root: ET.Element, volume_number: int, term_lock: Dict[str, Any]) -> List[Dict[str, str]]:
    """Add characters and other proper names; return those the volume spells differently."""
    characters = term_lock.setdefault("characters", {})
    locations = term_lock.setdefault("locations", {})
    differs: List[Dict[str, str]] = []

    for character in root.iterfind("character_roster/character"):
        jp = _text(character.find("identity/jp_name"))
        en = character.get("canonical_name", "").strip()
        if not jp or not en:
            continue
        if jp not in characters:
            # A name an earlier volume only mentioned may belong to a character now.
            characters[jp] = locations.pop(jp, None) or {"en": en, "locked": True, "first_seen_vol": volume_number}
        entry = characters[jp]
        if not _same_wording(entry.setdefault("en", en), en):
            differs.append(_difference(jp, entry["en"], en))
        reading = _text(character.find("identity/reading"))
        if reading:
            entry.setdefault("reading", reading)

    for entry_el in root.iterfind("name_map/entry"):
        jp, en = entry_el.get("jp", "").strip(), entry_el.get("en", "").strip()
        if entry_el.get("kind") == "term" or not jp or not en or jp in characters:
            continue
        entry = locations.setdefault(jp, {"en": en, "locked": True, "first_seen_vol": volume_number})
        if not _same_wording(entry.setdefault("en", en), en):
            differs.append(_difference(jp, entry["en"], en))
    return differs


def merge_terms(root: ET.Element, volume_number: int, term_lock: Dict[str, Any]) -> List[Dict[str, str]]:
    """Add the volume's cultural terms (food, clubs, school words, suffixes) under
    "terms", and return those it renders differently from the bible.

    A term that the bible already holds among its names is not written twice;
    its note goes to the name.
    """
    terms = term_lock.setdefault("terms", {})
    names = {**term_lock.get("locations", {}), **term_lock.get("characters", {})}
    found = [
        (el.get("jp", ""), el.get("target", ""), el.get("rule", "translate"), _text(el))
        for el in root.iterfind("cultural_glossary/term")
    ] + [
        (el.get("jp", ""), el.get("en", ""), el.get("rule", "translate"), _text(el))
        for el in root.iterfind("name_map/entry") if el.get("kind") == "term" or _text(el)
    ]
    differs: List[Dict[str, str]] = []
    for jp, en, rule, note in found:
        jp, en = jp.strip(), en.strip()
        if not jp or not en:
            continue
        known = names.get(jp) or terms.get(jp)
        if known is None:
            known = terms[jp] = {"en": en, "rule": rule, "first_seen_vol": volume_number}
        elif not _same_wording(known.get("en", ""), en):
            differs.append(_difference(jp, known.get("en", ""), en))
        if note:
            known.setdefault("notes", note)
    return differs


def merge_anchors(root: ET.Element, volume_number: int, doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """Add fixed lines and the volumes that use them; return those the volume words differently."""
    anchors = doc.setdefault("anchors", [])
    by_jp = {a["jp"]: a for a in anchors if isinstance(a, dict) and a.get("jp")}
    differs: List[Dict[str, str]] = []
    for el in root.iterfind("verbatim_anchors/anchor"):
        jp, en = _text(el.find("jp")), _text(el.find("en"))
        if not jp or not en:
            continue
        known = by_jp.get(jp)
        if known is None:
            known = {"jp": jp, "en": en, "locked": el.get("locked", "true").lower() != "false", "volumes": []}
            for field in ("category", "character"):
                if el.get(field):
                    known[field] = el.get(field)
            forbidden = [s.strip() for s in _text(el.find("forbidden_synonyms")).split(",") if s.strip()]
            if forbidden:
                known["forbidden_synonyms"] = forbidden
            known["context"] = _text(el.find("notes"))
            by_jp[jp] = known
            anchors.append(known)
        elif known.get("en") != en:
            differs.append(_difference(jp, known.get("en", ""), en))
        volumes = known.setdefault("volumes", [])
        if volume_number not in volumes:
            volumes.append(volume_number)
            volumes.sort()
    return differs


def merge_pack(
    root: ET.Element, volume_number: int, pack: Dict[str, Any], published_names: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Add the series title, new voices, and closing bands; return the characters
    whose voice the bible already had, since the volume may have moved it.

    published_names maps the volume's own spelling of a character to the bible's.
    """
    published = published_names or {}
    processed = pack.setdefault("volumes_processed", [])
    is_latest = not processed or volume_number >= max(processed)
    if volume_number not in processed:
        processed.append(volume_number)
        processed.sort()

    # find_series() finds a sequel's bible by this field. Never replace an
    # existing value: it may have been curated by hand.
    if not pack.get("series_title_jp"):
        title = derive_series_title_jp(volume_title_jp(root))
        if title:
            pack["series_title_jp"] = title
    if not pack.get("series_title_en") and _text(root.find("volume_identity/series_en")):
        pack["series_title_en"] = _text(root.find("volume_identity/series_en"))

    voices = pack.setdefault("character_voice_fingerprints", {})
    known_voices: List[str] = []
    for fp in root.iterfind("voice_fingerprints/fingerprint"):
        name = fp.get("character", "").strip()
        name = published.get(name, name)
        if not name:
            continue
        if name in voices:
            known_voices.append(name)
        voice = voices.setdefault(name, {
            "archetype": fp.get("archetype", ""),
            "register": fp.get("register", ""),
            "voice_pattern": _text(fp.find("voice_pattern")),
        })
        contraction = {m.get("id", ""): m.get("contraction") for m in fp.iterfind("mode") if m.get("contraction")}
        if contraction and "contraction_rate" not in voice:
            settings = voice.setdefault("contraction", {})
            if isinstance(settings, dict):
                for mode, setting in contraction.items():
                    settings.setdefault(mode, setting)

    bands: Dict[str, str] = {}
    tracker = root.find("eps_arc_tracker")
    if tracker is not None:
        for el in tracker.iterfind("character"):
            chapters = el.findall("chapter")
            band = chapters[-1].get("band") if chapters else None
            bands[el.get("character", "").strip()] = band or el.get("baseline_band", "")
    else:
        # A character's closing band is the one in the last chapter that lists them.
        for path in ("eps_signals/chapter/character", "chapter_plan/chapter/cast"):
            for el in root.iterfind(path):
                if el.get("band"):
                    bands[el.get("name", "").strip()] = el.get("band", "")
    endpoints = pack.setdefault("eps_endpoints", {})
    for name, band in bands.items():
        name = published.get(name, name)
        # An earlier volume written again must not undo where a later one ended.
        if name and band and (is_latest or name not in endpoints):
            endpoints[name] = band
    pack.setdefault("volume_cost_audits", {})
    return known_voices


def merge_titles(root: ET.Element, volume_number: int, pack: Dict[str, Any]) -> List[Dict[str, str]]:
    """Record the volume's own title and its chapter titles, Japanese beside
    English, and return the chapter titles that repeat an earlier volume's
    Japanese but not its English.

    A sequel's titles often repeat or bend an earlier one, and prep can only
    follow that if it sees both languages. Writing the same volume again
    replaces its own titles and no other volume's.
    """
    volume = str(volume_number)
    for field in ("title_jp", "title_en"):
        title = _text(root.find(f"volume_identity/{field}"))
        if title:
            pack.setdefault(field.replace("title", "volume_titles"), {})[volume] = title

    titles = []
    for title_el in root.iterfind("chapter_titles_en/chapter_title"):
        jp, en = _text(title_el.find("title_jp")), _text(title_el.find("title_en"))
        if jp and en and title_el.get("chapter_type") != "afterword":
            titles.append({"id": title_el.get("id", ""), "jp": jp, "en": en})
    recorded = pack.setdefault("chapter_titles", {})
    if titles:
        recorded[volume] = titles

    earlier: Dict[str, str] = {}
    for number in sorted((n for n in recorded if int(n) < volume_number), key=int):
        for title in recorded[number]:
            earlier.setdefault(title["jp"], title["en"])
    return [
        _difference(title["jp"], earlier[title["jp"]], title["en"])
        for title in titles
        if title["jp"] in earlier and earlier[title["jp"]] != title["en"]
    ]


# ── one volume, start to finish ───────────────────────────────────────────

def _count(term_lock: Dict[str, Any]) -> int:
    return sum(len(term_lock.get(kind, {})) for kind in ("characters", "locations", "terms"))


def left_to_write(pack: Dict[str, Any], volume_number: int) -> List[str]:
    """What no context.xml can supply: the parts that need someone to read the volume."""
    todo = []
    lore = pack.get("lore") or {}
    if not lore:
        todo.append("lore: the bible has none")
    elif int(lore.get("as_of_volume") or 0) < volume_number:
        todo.append(f"lore: it stops before volume {volume_number}")
    bare = [name for name, voice in pack.get("character_voice_fingerprints", {}).items() if not voice.get("samples")]
    if bare:
        todo.append("voice samples from the published English: " + ", ".join(bare))
    return todo


def plan_bible(
    volume_dir: Path, bible_dir: Path, series_id: Optional[str] = None, volume_number: Optional[int] = None,
) -> Tuple[Path, Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Merge one volume into its series bible in memory.

    Returns the bible's folder, its three documents, and a receipt. Writes nothing.
    """
    root = read_context(volume_dir / "context.xml")
    if root.find("character_roster/pending") is not None:
        raise BibleError(f"Prep has not filled {volume_dir / 'context.xml'} yet, so there is nothing to record.")
    try:
        manifest = json.loads((volume_dir / "manifest.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        manifest = {}
    title = volume_title_jp(root)
    resolved = series_id or find_series(bible_dir, opf_title_jp(root) or title) or root.get("series_id", "").strip()
    if not resolved:
        series_title = derive_series_title_jp(title)
        if not series_title:
            raise BibleError("No series_id, and context.xml has no Japanese title to make one from. Pass series_id.")
        resolved = "series_" + hashlib.sha256(series_title.encode("utf-8")).hexdigest()[:10]

    folder = bible_dir / resolved
    before = load_bible(folder)
    docs = copy.deepcopy(before)
    term_lock, anchors, pack = (docs[name] for name in BIBLE_FILES)
    number = resolve_volume_number(root, manifest, pack) if volume_number is None else volume_number
    for doc in docs.values():
        doc.setdefault("series_id", resolved)
    term_lock.setdefault("romanization_policy", "Standard Hepburn without macrons")

    names_that_differ = merge_names(root, number, term_lock)
    terms_that_differ = [d for d in merge_terms(root, number, term_lock) if d not in names_that_differ]
    anchors_that_differ = merge_anchors(root, number, anchors)
    characters = term_lock["characters"]
    published_names = {
        el.get("canonical_name", "").strip(): characters[_text(el.find("identity/jp_name"))]["en"]
        for el in root.iterfind("character_roster/character") if _text(el.find("identity/jp_name")) in characters
    }
    known_voices = merge_pack(root, number, pack, published_names)
    titles_that_differ = merge_titles(root, number, pack)

    return folder, docs, {
        "schema": "BibleWriteReceipt",
        "series_id": resolved,
        "volume_number": number,
        "volumes_processed": pack["volumes_processed"],
        "new_terms_added": _count(term_lock) - _count(before["term_lock"]),
        "new_anchors_added": len(anchors["anchors"]) - len(before["verbatim_anchors"].get("anchors", [])),
        "names_that_differ": names_that_differ,
        "terms_that_differ": terms_that_differ,
        "anchors_that_differ": anchors_that_differ,
        "titles_that_differ": titles_that_differ,
        "voices_already_in_bible": known_voices,
        "left_to_write": left_to_write(pack, number),
        "changed": docs != before,
        "bible_path": str(folder),
    }
