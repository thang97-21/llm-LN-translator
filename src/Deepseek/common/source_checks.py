"""Checks of a context.xml against the Japanese it was built from.

Prep runs them on what the model returned and the context-validator skill runs
them again before translation, so both judge by the same rules. Standard library
and ateji.py only. Each check returns plain sentences; none of them changes the document.
"""

from __future__ import annotations

import difflib
import itertools
import re
from typing import Dict, Iterable, List, Optional, Set, Tuple
from xml.etree import ElementTree as ET

from src.Deepseek.common.ateji import ledger_warnings

RUBY = re.compile(r"\{[^}]*\}")
KANJI = r"[一-鿿々〆ヶ]"
# A scene break may carry a label: ◆【愛沙視点】, ◇【愛沙視点】覚悟, ◇愛沙視点
BREAK = re.compile(r"^[\s　]*[※＊*◇◆〓☆★●■□○]{1,5}[\s　]*(?:【[^】]*】[^「」。]{0,12}|[^\s「」。]{1,10}視点)?[\s　]*$")
AFTERWORD = re.compile(r"^#+[ \t　]*(?:あとがき|後書き)", re.M)
SHORT = re.compile(r"じゃな|ちゃ[うっいわえ]|[てで]る(?!か)|んだ|けど")
FULL = re.compile(r"ではな|[てで]しま|[てで]い[るたな]|のだ|けれど")
# A "mixed" mode has to say where its full forms stay.
STATES_FULL_FORMS = re.compile(r"\bfull(?:er|-|\s)+(?:\w+\s+)?forms?\b|\buncontracted\b", re.I)
UNNAMED_NARRATORS = {"third_person", "uncertain", "obscured"}

KANA = {}
for row, vowels in (
    ("", "あいうえお"), ("k", "かきくけこ"), ("s", "さしすせそ"), ("t", "たちつてと"), ("n", "なにぬねの"),
    ("h", "はひふへほ"), ("m", "まみむめも"), ("r", "らりるれろ"), ("g", "がぎぐげご"), ("z", "ざじずぜぞ"),
    ("d", "だぢづでど"), ("b", "ばびぶべぼ"), ("p", "ぱぴぷぺぽ"),
):
    KANA.update({k: row + v for k, v in zip(vowels, "aiueo")})
KANA.update({"し": "shi", "ち": "chi", "つ": "tsu", "ふ": "fu", "じ": "ji", "ぢ": "ji", "づ": "zu",
             "や": "ya", "ゆ": "yu", "よ": "yo", "わ": "wa", "を": "o", "ん": "n", "ー": ""})


def squash(text: Optional[str]) -> str:
    return re.sub(r"\s+", "", RUBY.sub("", text or ""))


def roman(kana: str) -> str:
    kana = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in kana)
    out, double = "", False
    for i, c in enumerate(kana):
        if c in "ゃゅょ" and out.endswith("i"):
            glide = {"ゃ": "a", "ゅ": "u", "ょ": "o"}[c]
            out = out[:-1] + (glide if out.endswith(("shi", "chi", "ji")) else "y" + glide)
        elif c == "っ":
            double = True
        elif c in KANA:
            syllable = KANA[c]
            if double and syllable:
                out += "t" if syllable.startswith("ch") else syllable[0]
            double = False
            out += syllable
    return out


def fold(text: str) -> str:
    """One spelling for every accepted way to write a long vowel or a syllabic n."""
    text = re.sub(r"[^a-z]", "", text.lower().translate(str.maketrans("āīūēō", "aiueo")))
    text = re.sub(r"o[uh](?![aeiou])", "o", text)
    text = re.sub(r"([aiueo])\1+", r"\1", text)
    return re.sub(r"m(?=[bp])", "n", text)


def readings(kana: str) -> set[str]:
    """Romanizations of a printed reading. Ruby is often set in full-size kana (りよう for りょう)."""
    spots = [i for i, c in enumerate(kana) if c in "やゆよつ" and i]
    small = dict(zip("やゆよつ", "ゃゅょっ"))
    found = set()
    for n in range(min(len(spots), 3) + 1):
        for pick in itertools.combinations(spots, n):
            text = roman("".join(small[c] if i in pick else c for i, c in enumerate(kana)))
            # そういちろう is written Soichiro as well as Souichirou, しんどうあらた Shindo Arata.
            found |= {fold(text), fold(re.sub(r"ou(?=[aeiou])", "o", text))}
    return found


def verdict(en: str, kana: str) -> str:
    """"ok", "close" (one spelling of the name is wrong), or "far" (a gloss such as 英知{だれか}, not a name reading)."""
    words = [fold(w) for w in re.split(r"[\s-]+", re.sub(r"-(san|kun|chan|sama|sensei|senpai)$", "", en)) if fold(w)]
    # Ruby on a full name often covers one part of it (花苑紅{べに}), in either
    # name order, and a term may be half translated (清宮家, the Kiyomiya family).
    parts = {fold("".join(words[i:j])) for i in range(len(words)) for j in range(i + 1, len(words) + 1)}
    if len(words) == 2:
        parts.add(fold(words[1] + words[0]))
    found = readings(kana)
    if parts & found or any(len(w) > 4 and f.startswith(w) for w in parts for f in found):
        return "ok"
    if re.fullmatch(r"[ァ-ヶー]+", kana):
        return "far"  # 許可{パードゥン}: a foreign word, so its spelling is not romanization
    near = max((difflib.SequenceMatcher(None, a, b).ratio() for a in parts for b in found), default=0)
    return "close" if near >= 0.75 else "far"


def letters(text: Optional[str]) -> str:
    """The text without ruby, spaces, or punctuation, for comparing a quotation.
    ー goes too: books print a drawn-out ending with any dash (あるね─！)."""
    return re.sub(r"[\W_ー]+", "", RUBY.sub("", text or ""))


def sections_of(text: str) -> Tuple[List[str], int]:
    """A chapter's story lines, scene-break markers included, and how many
    sections the markers make. An afterword at the end is not part of the story."""
    afterword = AFTERWORD.search(text)
    lines = [RUBY.sub("", x).strip() for x in text[: afterword.start() if afterword else None].splitlines()]
    body = [x for x in lines if x and not x.startswith("#")]
    count, filled = 0, False
    for line in body:
        if BREAK.match(line):
            filled = False
        elif not filled:
            count, filled = count + 1, True
    return body, count


# ── names ─────────────────────────────────────────────────────────────────

def printed_readings(source: str) -> Dict[str, Set[str]]:
    """``{word: readings printed on it}``. A reading belongs to a word only when the
    whole word carries it: 花苑{はなその}, not the 紅{べに} of 花苑紅{べに}."""
    found: Dict[str, Set[str]] = {}
    for word, kana in re.findall(rf"(?<!{KANJI})({KANJI}+)\{{([ぁ-んァ-ヶー]+)\}}", source):
        found.setdefault(word, set()).add(kana)
    return found


def _names(root: ET.Element) -> Dict[str, str]:
    """Every Japanese name or term and its English, from name_map and the roster."""
    names = {squash(c.findtext("identity/jp_name")): c.get("canonical_name", "") for c in root.iterfind("character_roster/character")}
    names.update({squash(e.get("jp")): e.get("en", "") for e in root.iterfind("name_map/entry")})
    return {jp: en for jp, en in names.items() if jp and re.fullmatch(r"[A-Za-zāīūēō -]+", en)}


def misread_names(root: ET.Element, source: str) -> List[str]:
    """Names spelled against a reading the source prints, on the whole name or
    on the surname or given name inside it."""
    wrong: Dict[str, List[str]] = {}
    printed = printed_readings(source)
    for jp, en in _names(root).items():
        for word, kana in printed.items():
            # A surname or given name inside a longer one, but not a verb stem (年越 in 年越し).
            inside = jp != word and len(word) > 1 and (
                jp.endswith(word) or (jp.startswith(word) and not "ぁ" <= jp[len(word)] <= "ん"))
            if jp != word and not inside:
                continue
            judged = {verdict(en, k) for k in kana}
            if inside and any(fold(w).startswith(f) for w in en.split() for k in kana for f in readings(k)):
                continue  # the ruby stops inside the name: 沙也{さや}加, Sayaka
            if "ok" not in judged and "close" in judged:
                wrong.setdefault(word, []).append(en)
    return [
        f"{word} is printed with the reading {'/'.join(sorted(printed[word]))}, but it is spelled {', '.join(dict.fromkeys(spelled))}"
        for word, spelled in wrong.items()
    ]


def names_against_own_reading(root: ET.Element) -> List[str]:
    """Kanji names whose romanization misses the reading written beside it. Foreign
    names and titles (Homeroom Teacher) have no romanization to compare."""
    faults = []
    for c in root.iterfind("character_roster/character"):
        name, kana = c.get("canonical_name", ""), (c.findtext("identity/reading") or "").strip()
        name = re.sub(r"-(san|kun|chan|sama|sensei|senpai)$", "", name)
        kana = re.sub(r"(せんせい|せんぱい|さん|くん|ちゃん|さま)$", "", kana) if "-" in c.get("canonical_name", "") or " " not in name else kana
        if not re.fullmatch(r"[ぁ-んァ-ヶー・\s]+", kana) or not re.fullmatch(r"[A-ZĀĪŪĒŌ][a-zāīūēō]+( [A-ZĀĪŪĒŌ][a-zāīūēō]+)*", name):
            continue
        if not re.search(KANJI, c.findtext("identity/jp_name") or ""):
            continue
        orders = {fold("".join(p)) for p in itertools.permutations(name.split())} if len(name.split()) < 4 else {fold(name)}
        found = readings(re.sub(r"[・\s]", "", kana))
        if not orders & found and any(difflib.SequenceMatcher(None, a, b).ratio() >= 0.75 for a in orders for b in found):
            faults.append(f"roster: {name} does not match its own reading {kana}")
    return faults


def names_without_parts(root: ET.Element) -> List[str]:
    """People whose surname or given name has no entry of its own in name_map."""
    entries = {squash(e.get("jp")) for e in root.iterfind("name_map/entry")}
    missing = []
    for c in root.iterfind("character_roster/character"):
        jp = squash(c.findtext("identity/jp_name"))
        pieces = [p for p in re.split(r"[・＝=]", jp) if len(p) > 1]
        if len(pieces) > 1 and not all(p in entries for p in pieces):
            missing.append(jp)  # シリル・フェリクス
        # "Aisa's Mother" has two words but is not a surname and a given name.
        if len(c.get("canonical_name", "").split()) != 2 or "'" in c.get("canonical_name", "") or not re.fullmatch(rf"(?:{KANJI}|[ぁ-んァ-ヶー]){{2,8}}", jp):
            continue
        cuts = range(1, len(jp))
        if not (any(jp[:i] in entries for i in cuts) and any(jp[i:] in entries for i in cuts)):
            missing.append(jp)
    return missing


# ── quotations ────────────────────────────────────────────────────────────

def quotes_not_in_source(root: ET.Element, source: str) -> List[str]:
    """Quoted Japanese that the source does not contain. Punctuation is ignored,
    wording is not. A quotation may skip words inside one line (…), but one
    joined from two lines counts as invented."""
    text, lines, faults = letters(source), [letters(line) for line in source.splitlines()], []
    # Ruby is often printed in full-size kana, and a signal may quote the ruby itself.
    level = str.maketrans("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ", "あいうえおつやゆよわアイウエオツヤユヨワ")
    ruby = {re.sub(r"[\W_ー]+", "", r).translate(level) for r in RUBY.findall(source)}

    def quoted(quote: str) -> bool:
        wanted = letters(quote)
        if wanted in text or wanted.translate(level) in ruby:
            return True
        pieces = [re.escape(x) for x in map(letters, re.split(r"…+|\.{3,}", quote)) if x]
        return len(pieces) > 1 and any(re.search(".*".join(pieces), line) for line in lines)

    def check(where: str, quote: Optional[str], shortest: int = 1) -> None:
        if len(letters(quote)) >= shortest and not quoted(quote or ""):
            faults.append(f"{where}: quoted JP line not found: {squash(quote)[:40]}")

    for f in root.iterfind("voice_fingerprints/fingerprint"):
        for m in f.iterfind("mode"):
            for q in m.iterfind("jp"):
                check(f"{f.get('character')} [{m.get('id')}]", q.text)
    for e in root.iterfind("relationship_graph/dyad/edge"):
        for q in e.iterfind("stage/jp"):
            check(f"{e.get('from')} -> {e.get('to')}", q.text)
    for block in ("chapter_plan", "chapter_signals"):
        for c in root.iterfind(f"{block}/chapter"):
            for s in c.iterfind("signal"):
                for q in re.findall(r"「([^「」]+)」", s.get("detail") or s.text or ""):
                    check(f"{c.get('id')} signal {s.get('name')}", q, shortest=6)
    return faults


def unexplained_signals(root: ET.Element) -> List[str]:
    """Signals that quote the Japanese but never say what the risk is."""
    return [
        f"{c.get('id')} {s.get('name')}"
        for block in ("chapter_plan", "chapter_signals")
        for c in root.iterfind(f"{block}/chapter")
        for s in c.iterfind("signal")
        if len(re.findall(r"[A-Za-z']{2,}", s.get("detail") or s.text or "")) < 4
    ]


def genders_without_evidence(root: ET.Element) -> List[str]:
    """Characters whose pronouns rest on no quoted or stated evidence."""
    return [
        c.get("canonical_name", "?")
        for c in root.iterfind("character_roster/character")
        if (g := c.find("identity/gender")) is not None and not "".join(g.itertext()).strip()
    ]


# ── sections and voices ───────────────────────────────────────────────────

def section_faults(root: ET.Element, chapters: Iterable[Tuple[str, str]]) -> List[str]:
    planned = {c.get("id", "").upper(): c for c in root.iterfind("chapter_plan/chapter")}
    faults = []
    for chapter_id, text in chapters:
        node = planned.get(chapter_id.upper())
        if node is None:
            continue
        body, count = sections_of(text)
        listed = node.findall("section")
        if len(listed) < count:
            faults.append(f"{chapter_id}: {count} sections in JP, {len(listed)} in chapter_plan")
        for s in listed:
            start, exact = letters(s.get("starts")), squash(s.get("starts"))
            if not exact or not any(
                squash(line).startswith(exact) or (start and letters(line).startswith(start)) for line in body
            ):
                faults.append(f"{chapter_id} section {s.get('n')}: no JP line starts with {s.get('starts') or '(empty)'}")
    return faults


def vague_mixed_modes(root: ET.Element) -> List[str]:
    """"mixed" modes that never say where the full forms stay."""
    return [
        f"{f.get('character')} [{m.get('id')}]"
        for f in root.iterfind("voice_fingerprints/fingerprint")
        for m in f.iterfind("mode")
        if m.get("contraction") == "mixed"
        and not STATES_FULL_FORMS.search(" ".join([f.findtext("voice_pattern") or "", *m.itertext()]))
    ]


def settings_against_quotes(root: ET.Element) -> List[str]:
    """Speech set to held or mixed although every quoted line uses short forms."""
    faults = []
    for f in root.iterfind("voice_fingerprints/fingerprint"):
        speech = f.find("mode[@id='speech']")
        if speech is None or speech.get("contraction") not in ("held", "mixed"):
            continue
        who = f.get("character")
        quoted = {q.text or "" for q in speech.iterfind("jp")}
        for e in root.iterfind("relationship_graph/dyad/edge"):
            if e.get("from") == who:
                quoted |= {q.text or "" for q in e.iterfind("stage/jp")}
        text = "\n".join(map(squash, quoted))
        short, full = len(SHORT.findall(text)), len(FULL.findall(text))
        if short >= 3 and not full:
            faults.append(f"{who}: speech is {speech.get('contraction')}, but the quoted lines have {short} short forms and no full one")
    return faults


def source_warnings(root: ET.Element, chapters: List[Tuple[str, str]]) -> List[str]:
    """Everything above, for a schema 2.0 document fresh from prep."""
    source = "\n".join(text for _, text in chapters)
    warnings = [f"name: {x}" for x in misread_names(root, source) + names_against_own_reading(root)]
    if missing := names_without_parts(root):
        warnings.append(f"name_map: no separate surname and given-name entries for {', '.join(missing)}")
    warnings += [f"quote: {x}" for x in quotes_not_in_source(root, source)]
    if silent := unexplained_signals(root):
        warnings.append(f"signal: quoted without saying what the risk is: {', '.join(silent)}")
    if unproven := genders_without_evidence(root):
        warnings.append(f"gender: no evidence given for {', '.join(unproven)}")
    warnings += [f"section: {x}" for x in section_faults(root, chapters)]
    warnings += [f"voice: {x}" for x in settings_against_quotes(root)]
    if vague := vague_mixed_modes(root):
        warnings.append(f"voice: mixed, without saying where the full forms stay: {', '.join(vague)}")
    warnings += ledger_warnings(root, chapters)
    return warnings
