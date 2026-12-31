"""Names written in katakana that are not Japanese: checks, and the name sheet.

The source rarely gives such a name an English spelling, and the English it does
print can be wrong, so prep builds one and records why. This module compares the
result with the katakana and the page, and lists it for a person to approve.
Changing a name is cheap before translation and tedious after it. The working
attributes (origin, basis, printed, alt) never reach the translator:
context_view passes on only the Japanese and the chosen English.
"""

from __future__ import annotations

import difflib
import itertools
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple
from xml.etree import ElementTree as ET

SHEET = "NAME_SHEET.md"
BASES = {
    "chosen": "you chose it",
    "series": "earlier volume",
    "real": "real name or brand",
    "meaning": "words with a meaning",
    "printed": "printed in the book",
    "invented": "built from the katakana",
}
_SEPARATOR = r"[・＝=\s]"
_KATAKANA_NAME = re.compile(rf"[ァ-ヶー](?:[ァ-ヶー]|{_SEPARATOR}|[A-ZＡ-Ｚ](?![A-Za-zＡ-Ｚａ-ｚ]))+")

_ROWS = {
    "": "アイウエオ", "k": "カキクケコ", "s": "サシスセソ", "t": "タチツテト", "n": "ナニヌネノ", "h": "ハヒフヘホ",
    "m": "マミムメモ", "r": "ラリルレロ", "g": "ガギグゲゴ", "z": "ザジズゼゾ", "d": "ダヂヅデド", "b": "バビブベボ",
    "p": "パピプペポ",
}
_KANA = {kana: row + vowel for row, line in _ROWS.items() for kana, vowel in zip(line, "aiueo")}
_KANA.update({"シ": "shi", "チ": "chi", "ツ": "tsu", "フ": "fu", "ジ": "ji", "ヂ": "ji", "ヅ": "zu", "ヤ": "ya", "ユ": "yu",
              "ヨ": "yo", "ワ": "wa", "ヲ": "o", "ン": "n", "ヴ": "vu", "ヵ": "ka", "ヶ": "ke", "ー": "", "ッ": ""})
_SMALL = dict(zip("ァィゥェォャュョヮ", ("a", "i", "u", "e", "o", "ya", "yu", "yo", "wa")))


def romaji(katakana: str) -> str:
    """Plain romanization, with ヴィ, ティ, シェ and the like as single syllables."""
    out: List[str] = []
    for kana in unicodedata.normalize("NFKC", katakana):
        small = _SMALL.get(kana)
        if small and out and out[-1]:
            stem = re.sub(r"[aiueo]$", "", out[-1])
            if stem in ("sh", "ch", "j") and small[0] == "y":
                small = small[1:]
            out[-1] = (stem or "w") + small
        else:
            out.append(small or _KANA.get(kana, ""))
    return "".join(out)


def _sounds(text: str, keep_r: bool = True) -> str:
    """The consonants, with those that katakana cannot tell apart made equal."""
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if "a" <= c <= "z")
    text = re.sub(r"(.)\1+", r"\1", text)
    for pattern, sound in (
        (r"sch|tsch|tch|sh|ch|ts|th|tz|cz", "s"), (r"ph", "f"), (r"gh(?=t|$)|(?<=[ckgr])h", ""), (r"ck|q", "k"),
        (r"x", "ks"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"(?<=[aeiouy])h(?![aeiouy])", ""),
    ):
        text = re.sub(pattern, sound, text)
    if not keep_r:  # Markham is マーカム: an r that closes a syllable is only a long vowel
        text = re.sub(r"(?<=[aeiouy])r(?![aeiouy])", "", text)
    return re.sub(r"[aeiouwy]", "", text).translate(str.maketrans("jzdvlhmg", "sstbrfnk"))


def sounds_alike(en: str, katakana: str) -> float:
    """0 to 1: how well the English fits the katakana, by consonants alone."""
    wanted = _sounds(romaji(katakana))
    if not wanted:
        return 1.0
    # The English may add a surname that the Japanese leaves out (アリス, Alice Drake).
    spelled = [en, *en.split()] if not re.search(_SEPARATOR, katakana.strip()) else [en]
    return max(
        difflib.SequenceMatcher(None, _sounds(x, r), wanted, autojunk=False).ratio() for x in spelled for r in (True, False))


def raw_romaji(en: str, katakana: str) -> bool:
    """True where the vowels that Japanese adds are still in the English: Furen, Riru."""
    plain = re.sub(r"[^a-z]", "", en.lower())
    return plain == re.sub(r"[^a-z]", "", romaji(katakana)) and bool(
        re.search(r"(?:[kgfbpmr]|(?<!t)s|z)u(?=[^aeiouy]|$)|[td]o(?=r[aeiou])", plain))


@dataclass
class ForeignName:
    jp: str
    en: str
    kind: str = ""
    origin: str = ""
    basis: str = ""
    printed: str = ""
    alt: str = ""

    @property
    def parts(self) -> List[Tuple[str, str]]:
        """Katakana parts beside their English words, where the two line up."""
        kana, words = [p for p in re.split(_SEPARATOR + "+", self.jp) if p], self.en.split()
        return list(zip(kana, words)) if len(kana) == len(words) else [(self.jp, self.en)]


def foreign_names(root: ET.Element) -> List[ForeignName]:
    found: Dict[str, ForeignName] = {}
    japanese: Set[str] = set()
    for e in root.iterfind("name_map/entry"):
        jp, kind = (e.get("jp") or "").strip(), e.get("kind", "")
        if not _KATAKANA_NAME.fullmatch(jp):
            continue
        if e.get("origin", "").lower() == "japanese":
            japanese.add(jp)
        elif kind == "person" or (e.get("basis") and kind != "term"):
            found[jp] = ForeignName(jp, e.get("en", ""), kind, *(e.get(k, "") for k in ("origin", "basis", "printed", "alt")))
    for c in root.iterfind("character_roster/character"):
        jp = (c.findtext("identity/jp_name") or "").strip()
        if _KATAKANA_NAME.fullmatch(jp) and jp not in found and jp not in japanese:
            found[jp] = ForeignName(jp, c.get("canonical_name", ""), "person")
    return list(found.values())


def printed_spellings(source: str, names: List[ForeignName]) -> Dict[str, List[str]]:
    """Latin spellings in the source that belong to a katakana name: ruby on it,
    or a word with exactly its consonants (マホークル, 《Ｍａｈｏｋｌ》)."""
    text = unicodedata.normalize("NFKC", source)
    latin = r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’.\- ]*[A-Za-zÀ-ÿ]"
    ruby = [(b, a) for a, b in re.findall(rf"({latin})\{{([ァ-ヶー・]+)\}}", text)]
    ruby += re.findall(rf"([ァ-ヶー・]+)\{{({latin})\}}", text)
    words = set(re.findall(r"[A-Za-zÀ-ÿ]{4,}", text))
    found: Dict[str, List[str]] = {}
    for name in names:
        for kana in dict.fromkeys([name.jp, *(p for p, _ in name.parts)]):
            sound, vowel_first = _sounds(romaji(kana)), romaji(kana)[:1] in "aiueo"
            hits = {spelled for word, spelled in ruby if _full_size(word) == _full_size(kana)}
            if len(sound) >= 3:
                hits |= {w for w in words if _sounds(w) == sound and (w[0].lower() in "aeiou") == vowel_first}
            if hits:
                found.setdefault(name.jp, []).extend(sorted(hits - set(found.get(name.jp, []))))
    return found


def _full_size(kana: str) -> str:
    return kana.translate(str.maketrans("ァィゥェォャュョッヮ", "アイウエオヤユヨツワ"))


def name_faults(root: ET.Element, source: str) -> Dict[str, List[str]]:
    """``{katakana: what to look at}``. Never proof of an error: only the author
    knows an invented name."""
    names = foreign_names(root)
    faults: Dict[str, List[str]] = {n.jp: [] for n in names}
    seen_in_book = unicodedata.normalize("NFKC", source).casefold()
    printed = printed_spellings(source, names)
    for n in names:
        add = faults[n.jp].append
        if n.basis == "chosen":
            continue
        for spelled in printed.get(n.jp, []):
            known = f" {n.en} ; {unicodedata.normalize('NFKC', n.printed)} ".casefold()
            if spelled.casefold() not in known:
                add(f"the book prints {spelled}; keep another spelling only if that is a slip")
        for spelled in filter(None, (p.strip() for p in n.printed.split(";"))):
            if unicodedata.normalize("NFKC", spelled).casefold() not in seen_in_book:
                add(f"the entry says the book prints {spelled}, which is not in the book")
        if n.basis == "printed" and n.en.casefold() not in unicodedata.normalize("NFKC", n.printed).casefold():
            add("the basis is the printed spelling, but the two differ")
        if n.basis not in BASES:
            add("no basis given" if not n.basis else f"unknown basis {n.basis}")
        if n.basis == "invented" and not n.alt:
            add("invented, with no alternative offered")
        if any(raw_romaji(en, kana) for kana, en in n.parts):
            add("still plain romaji")
        elif n.basis != "meaning" and n.en and sounds_alike(n.en, n.jp) < 0.6:
            add("does not sound like the katakana")
    spelled: Dict[str, Dict[str, str]] = {}
    for n in names:
        for kana, en in n.parts:
            spelled.setdefault(kana, {}).setdefault(en.casefold(), n.jp)
    for kana, ways in spelled.items():
        if len(ways) > 1:
            for jp in ways.values():
                faults[jp].append(f"{kana} is spelled {len(ways)} ways: {', '.join(sorted(ways))}")
    people = {n.jp: n.parts[0] for n in names if n.kind == "person"}
    for (a, (kana_a, x)), (b, (kana_b, y)) in itertools.combinations(people.items(), 2):
        if kana_a != kana_b and len(x) > 3 and x[0] == y[0] and _one_letter_apart(x.lower(), y.lower()):
            faults[a].append(f"easily confused with {y}")
            faults[b].append(f"easily confused with {x}")
    return {jp: found for jp, found in faults.items() if found}


def _one_letter_apart(x: str, y: str) -> bool:
    if x == y or abs(len(x) - len(y)) > 1:
        return x == y
    same = next((i for i, (a, b) in enumerate(zip(x, y)) if a != b), min(len(x), len(y)))
    return x[same + 1:] == y[same + 1:] or x[same:] == y[same + 1:] or x[same + 1:] == y[same:]


def render_sheet(volume_id: str, root: ET.Element, source: str) -> Optional[str]:
    """The names for a person to approve, or None when the volume has none."""
    names, faults = foreign_names(root), name_faults(root, source)
    if not names:
        return None
    text = unicodedata.normalize("NFKC", source)
    count = {n.jp: text.count(unicodedata.normalize("NFKC", n.jp)) for n in names}
    open_first = sorted(names, key=lambda n: (not (n.jp in faults or n.basis == "invented"), -count[n.jp]))
    cell = lambda value: str(value or "").replace("|", "/").replace("\n", " ") or "–"
    lines = [
        f"# Foreign names: {volume_id}",
        "",
        "Approve these before translating. Names to decide come first, then by how often they appear.",
        "To change one, before any chapter is translated:",
        "",
        f'    python scripts/name_sheet.py "{volume_id}" --set "{open_first[0].jp}=New Spelling"',
        "",
        "| Japanese | English | Why | Origin | Printed in the book | Other spellings | Uses | Look at |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for n in open_first:
        lines.append("| " + " | ".join(map(cell, (
            n.jp, n.en, BASES.get(n.basis, n.basis), n.origin, n.printed, n.alt, count[n.jp], "; ".join(faults.get(n.jp, []))))) + " |")
    return "\n".join(lines) + "\n"
