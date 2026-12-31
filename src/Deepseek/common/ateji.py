"""Find ruby that gives a word a second meaning, and check prep's ateji_ledger.

A light novel prints tens of thousands of readings and a few dozen real double
meanings (東京{違う世界}). ``find_candidates`` drops what a dictionary explains,
so prep judges a short list and nothing is left to chance. It never decides that
a candidate IS a double meaning: that takes the scene. Standard library only.

data/japanese_readings.json is derived from KANJIDIC2 and JMdict (EDRDG,
CC BY-SA 4.0); see data/README.md.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

BLOCK = "ateji_ledger"
TYPES = ("pointer", "verdict", "stake", "mask", "double_self", "coined")
WEIGHTS = ("A", "B", "C")

_KANJI = "一-鿿㐀-䶿豈-﫿々〆ヶ"
_RUN = (
    rf"[{_KANJI}](?:[{_KANJI}]|[／/・](?=[{_KANJI}]))*"  # 兄妹／姉弟 is one base
    r"|[ァ-ヴヷ-ヺー・]+|[A-Za-zＡ-Ｚａ-ｚ0-9０-９]+|[ぁ-んー]+|[^\s{}]"
)
_RUBY = re.compile(rf"({_RUN})\{{([^{{}}\n]+)\}}")
_HAS_KANJI = re.compile(rf"[{_KANJI}]")
_LATIN = re.compile(r"[A-Za-zＡ-Ｚａ-ｚ]")
_KATAKANA = re.compile(r"[ァ-ヴ]")
_WORDLIKE = re.compile(rf"[{_KANJI}ぁ-んァ-ヴA-Za-zＡ-Ｚａ-ｚ0-9０-９]")  # else emphasis dots
_AFTERWORD = re.compile(r"^#+[ \t　]*(?:あとがき|後書き)", re.M)
_DATA = Path(__file__).with_name("data") / "japanese_readings.json"

_LARGE = str.maketrans("ぁぃぅぇぉっゃゅょゎ", "あいうえおつやゆよわ")
_PLAIN = str.maketrans("がぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽ", "かきくけこさしすせそたちつてとはひふへほはひふへほ")


def normal(kana: str) -> str:
    """One form for a reading: ruby is often set in full-size kana, and voicing
    and long vowels shift inside compounds."""
    kana = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in kana)
    return re.sub(r"[ー・\s　]", "", kana).translate(_LARGE).translate(_PLAIN).replace("お", "う")


@lru_cache(maxsize=1)
def _readings() -> Tuple[Dict[str, Tuple[str, ...]], Dict[str, Tuple[str, ...]]]:
    data = json.loads(_DATA.read_text(encoding="utf-8"))
    return tuple({k: tuple(v.split()) for k, v in data[part].items()} for part in ("kanji", "words"))


@lru_cache(maxsize=65536)
def is_reading(base: str, ruby: str) -> bool:
    """Whether a dictionary explains ``ruby`` as a pronunciation of ``base``, or of
    its last part: the base we see can start with the word before it (最近凪{なぎ})."""
    kanji, words = _readings()
    want = normal(ruby)

    def spell(i: int, rest: str) -> bool:
        if i == len(base):
            return not rest
        for j in range(len(base), i, -1):  # irregular words first: 今日 is きょう
            if any(rest.startswith(w) and spell(j, rest[len(w):]) for w in words.get(base[i:j], ())):
                return True
        options = kanji.get(base[i], ())
        if base[i] == "々" and i:
            options = kanji.get(base[i - 1], ())
        for r in options:
            if rest.startswith(r) and spell(i + 1, rest[len(r):]):
                return True
            # 一 + 緒 is いっしょ: the first reading ends in a small っ.
            if len(r) > 1 and i + 1 < len(base) and rest.startswith(r[:-1] + "つ") and spell(i + 1, rest[len(r):]):
                return True
        return False

    return any(spell(i, want) for i in range(len(base)))


@dataclass
class Candidate:
    base: str
    ruby: str
    group: str  # "meaning", "reading" or "katakana"
    places: List[Tuple[str, int, str]] = field(default_factory=list)  # chapter, line, text around it

    @property
    def jp(self) -> str:
        return f"{self.base}{{{self.ruby}}}"


def _group(base: str, ruby: str) -> Optional[str]:
    if not _WORDLIKE.search(ruby) or base == ruby:
        return None
    if _HAS_KANJI.search(ruby) or _LATIN.search(ruby):
        return "meaning"
    if not _HAS_KANJI.search(base):
        if normal(base) == normal(ruby):
            return None
        # ＨＲ{ホームルーム} and 2{ツー} spell a word out; ＪＵＮ{わたし} does not.
        spelled_out = re.fullmatch(r"[^ぁ-んァ-ヴ]+", base) and re.fullmatch(r"[ァ-ヴー・\s　]+", ruby)
        return None if spelled_out else "meaning"
    if _KATAKANA.search(ruby):
        # Only a known word excuses katakana: 露出愛{ロシア} can be sounded out, and is a pun.
        return None if normal(ruby) in _readings()[1].get(base, ()) else "katakana"
    if not re.search(r"[／/]", base) and is_reading(base.replace("・", ""), ruby):
        return None  # two words sharing one ruby (兄妹／姉弟) are never a plain reading
    return "reading"


def find_candidates(
    chapters: Iterable[Tuple[str, str]], name_map: Optional[ET.Element] = None
) -> List[Candidate]:
    """Every ruby no dictionary explains, once per pair, in reading order. Names the
    name_map already romanizes the same way are left out."""
    names: Dict[str, str] = {}
    if name_map is not None:
        names = {e.get("jp", ""): e.get("en", "") for e in name_map.iterfind("entry") if e.get("kind") != "term"}
    found: Dict[Tuple[str, str], Candidate] = {}
    for chapter_id, text in chapters:
        end = _AFTERWORD.search(text)
        for number, line in enumerate(text[: end.start() if end else None].splitlines(), 1):
            matches = list(_RUBY.finditer(line))
            split = _split_readings(matches)
            for m in matches:
                base, ruby = m.group(1), m.group(2).strip()
                key = (base, ruby)
                if m.start() in split:
                    continue
                if key not in found:
                    group = _group(base, ruby)
                    if group is None or (group != "meaning" and _is_known_name(base, ruby, names)):
                        continue
                    found[key] = Candidate(base, ruby, group)
                around = re.sub(r"\{[ぁ-んー]+\}", "", line[max(0, m.start() - 24): m.start()])[-14:]
                after = re.sub(r"\{[^{}]*\}", "", line[m.end(): m.end() + 24])[:10]
                found[key].places.append((chapter_id, number, f"{around}{base}{{{ruby}}}{after}"))
    return list(found.values())


def _split_readings(matches: List[re.Match]) -> set[int]:
    """Where ruby is printed kanji by kanji, 初{う}心{ぶ}, only the whole word 初心 has
    a reading. Returns the starts of the parts a dictionary explains together."""
    explained: set[int] = set()
    for i in range(len(matches)):
        for j in range(i + 1, len(matches)):
            if matches[j].start() != matches[j - 1].end():
                break
            run = matches[i: j + 1]
            if is_reading("".join(m.group(1) for m in run), "".join(m.group(2) for m in run)):
                explained.update(m.start() for m in run)
    return explained


def _is_known_name(base: str, ruby: str, names: Dict[str, str]) -> bool:
    from src.Deepseek.common.source_checks import verdict

    return any(jp and (base.endswith(jp) or jp.endswith(base)) and verdict(en, ruby) == "ok" for jp, en in names.items())


_GROUP_TITLES = {
    "meaning": "Ruby that is itself a word, not a reading. Most of these are real",
    "reading": "Readings the dictionary does not know. Many are names or rare readings",
    "katakana": "Katakana over kanji. Many are loanword glosses or fixed game terms",
}


def candidate_note(chapters: Iterable[Tuple[str, str]], name_map: Optional[ET.Element] = None) -> str:
    """The list prep sorts, for the ateji_ledger task."""
    candidates = find_candidates(chapters, name_map)
    if not candidates:
        return "<ateji_candidates>\nThe search found none.\n</ateji_candidates>"
    lines = ["<ateji_candidates>"]
    for group, title in _GROUP_TITLES.items():
        rows = [c for c in candidates if c.group == group]
        if not rows:
            continue
        lines.append(f"{title}:")
        for c in rows:
            chapter, number, around = c.places[0]
            others = list(dict.fromkeys(p[0] for p in c.places if p[0] != chapter))
            more = f" (x{len(c.places)}{'; also ' + ', '.join(others) if others else ''})" if len(c.places) > 1 else ""
            lines.append(f"- {chapter} line {number}: {around}{more}")
    lines.append("</ateji_candidates>")
    return "\n".join(lines)


# ── the finished ledger ───────────────────────────────────────────────────

def _pairs(text: str) -> List[Tuple[str, str]]:
    """``[(last character of the base, ruby)]``: prep may quote a longer base than
    the search saw (男の子{高村夕} for 子{高村夕})."""
    return [(m.group(1)[-1], normal(m.group(2))) for m in _RUBY.finditer(text or "")]


def ledger_warnings(root: ET.Element, chapters: Sequence[Tuple[str, str]]) -> List[str]:
    """Candidates prep never sorted, and entries that are wrong or say too little."""
    ledger = root.find(BLOCK)
    if ledger is None:
        return []
    candidates = find_candidates(chapters, root.find("name_map"))
    if ledger.find("pending") is not None:
        real = [c.jp for c in candidates if c.group == "meaning"]
        return [f"ateji: the ledger is pending, but the search found {', '.join(real[:8])}"] if real else []
    warnings: List[str] = []
    entries = ledger.findall("ateji")
    sorted_pairs = {p for e in entries for p in _pairs(e.get("jp", ""))}
    sorted_pairs |= {p for o in ledger.iterfind("ordinary") for p in _pairs(o.text or "")}
    skipped = [c for c in candidates if (c.base[-1], normal(c.ruby)) not in sorted_pairs]
    if skipped:
        shown = ", ".join(f"{c.jp} ({c.places[0][0]})" for c in skipped[:20])
        warnings.append(f"ateji: {len(skipped)} of {len(candidates)} candidates not sorted: {shown}")
    text = {chapter_id.upper(): set(_pairs(body)) for chapter_id, body in chapters}
    for e in entries:
        where = f"ateji {e.get('chapter') or '?'} {e.get('jp') or '(no jp)'}"
        pairs = _pairs(e.get("jp", ""))
        if not pairs or not set(pairs) <= text.get((e.get("chapter") or "").upper(), set()):
            warnings.append(f"{where}: not printed in that chapter")
        if e.get("type") not in TYPES:
            warnings.append(f"{where}: unknown type {e.get('type')!r}")
        if e.get("weight") not in WEIGHTS:
            warnings.append(f"{where}: unknown weight {e.get('weight')!r}")
        if not (e.get("written") and e.get("voiced")):
            warnings.append(f"{where}: does not give both meanings")
        if e.get("weight") in ("A", "B") and not "".join(e.itertext()).strip():
            warnings.append(f"{where}: no intent")
    return warnings


def ledger_by_chapter(root: Optional[ET.Element]) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """``{chapter id: {"ateji": [...], "ateji_habits": [...]}}`` for the translators."""
    ledger = root.find(BLOCK) if root is not None else None
    if ledger is None or ledger.find("pending") is not None:
        return {}
    chapters: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}

    def record(chapter_id: str) -> Dict[str, List[Dict[str, Any]]]:
        return chapters.setdefault(chapter_id, {"ateji": [], "ateji_habits": []})

    for e in ledger.iterfind("ateji"):
        first = (e.get("chapter") or "").strip()
        if not first or not e.get("jp"):
            continue
        item = {k: v.strip() for k, v in e.attrib.items() if k not in ("chapter", "recurs") and v.strip()}
        item["intent"] = " ".join("".join(e.itertext()).split())
        record(first)["ateji"].append(item)
        for later in dict.fromkeys(re.findall(r"CHAPTER_\w+", e.get("recurs") or "")):
            if later != first:
                record(later)["ateji"].append({**item, "first": first})
    for h in ledger.iterfind("habit"):
        note = " ".join("".join(h.itertext()).split())
        for chapter_id in re.findall(r"[\w-]+", h.get("chapters") or ""):
            if note:
                record(chapter_id)["ateji_habits"].append({"narrator": h.get("narrator", ""), "note": note})
    return chapters


def guidance_lines(record: Dict[str, Any]) -> List[str]:
    """One chapter's ledger as lines for the translator's user turn."""
    entries, habits = record.get("ateji") or [], record.get("ateji_habits") or []
    if not entries and not habits:
        return []
    lines = [
        "Ateji in this chapter, as prep read them. The meanings are glosses, not wording to copy: carry both and "
        "choose the move yourself. Where the scene disagrees with a label, trust the scene:"
    ]
    for h in habits:
        lines.append(f"- habit{' of ' + h['narrator'] if h['narrator'] else ''}: {h['note']}")
    for e in entries:
        head = ", ".join(filter(None, (e.get("type"), f"weight {e['weight']}" if e.get("weight") else "")))
        facts = [f"written: {e.get('written', '?')}", f"voiced: {e.get('voiced', '?')}"]
        if e.get("knows"):
            facts.append(f"in on it: {e['knows']}")
        if e.get("first"):
            facts.append(f"first used in {e['first']}, so keep any wording settled there")
        if e.get("intent"):
            facts.append(f"intent: {e['intent']}")
        lines.append(f"- {e['jp']} ({head}) " + "; ".join(facts))
    return lines
