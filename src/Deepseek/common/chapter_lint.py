"""Deterministic post-generation chapter lint checks (PE-4).

Zero-API, zero-cost guards that catch 0.01%-slip mechanical and contract errors
before or immediately after saving `EN/CHAPTER_NN_EN.md`:

1. POV `<forbidden_vocabulary>` scanner — parses explicit banned literal tokens
   (parenthetical lists like `(slay, no cap, rizz, lit, vibe)` and quoted
   literals) plus strict no-profanity rules (`does not swear`) from
   `context.xml`'s `<character_roster>`, scoped to active characters / POV
   sections so another narrator's legal voice never triggers a false alarm.
2. Narration `~` / `♪` leak guard — flags wave dashes or musical notes that
   escaped outside quoted dialogue or Markdown blockquotes into narration prose.
3. Stray leading-whitespace guard — flags single-paragraph leading spaces while
   exempting indented list continuations (`1. ... /    continuation`) and
   intentional multi-line structured blocks.
4. Mechanical surface smoke check — flags common glued/fused function-word
   typos (e.g. `thereprobably`), missing spaces after sentence-closing
   punctuation, and the fake-out interjection misspelling `psyche` (while
   exempting legitimate noun uses like `her psyche`).

Every check is advisory by default (recorded in `.context/anchor_reconciliation.json`,
`QC/lint_warnings.md`, and `QCReport["lint_flags"]`) so a minor polish slip never
wastes a paid chapter re-translation while guaranteeing operators see it immediately.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from xml.etree import ElementTree as ET

# ── 1. Forbidden vocabulary parsing & scanning ────────────────────────────────

_PAREN_LIST_RE = re.compile(r"\(([^()]{2,140})\)")
_QUOTED_TOKEN_RE = re.compile(r"""['"“‘]([A-Za-z][A-Za-z0-9' -]{0,24})['"”’]""")
_NO_PROFANITY_RE = re.compile(
    r"\b(?:does\s+not\s+swear|never\s+swears?|no\s+(?:swearing|profanity|cursing)|avoid\s+profanity)\b",
    re.IGNORECASE,
)
# Conditional/temporal clauses describe scene-dependent rules (e.g.
# "honorific 'Yami-senpai' after their final parting — reserve it for flashbacks"),
# never unconditional chapter-wide literal bans.
_CONDITIONAL_RULE_RE = re.compile(
    r"\b(?:after|before|until|unless|except|only\s+(?:in|for|when|during)|"
    r"reserve\s+it\s+for|in\s+front\s+of|when\s+speaking\s+to)\b",
    re.IGNORECASE,
)
# Tight, high-precision profanity set for characters whose roster explicitly
# declares "she does not swear" / "no profanity". Deliberately excludes mild
# words like "crap" or "darn" unless unambiguously profane, and excludes
# non-profane idioms like "shell" via \b boundaries.
_STRICT_PROFANITY_TOKENS: Tuple[str, ...] = (
    "fuck", "fucking", "fucked", "fucker", "motherfucker",
    "shit", "shitty", "bullshit",
    "bitch", "bitching",
    "asshole", "bastard",
    "damn", "dammit", "goddamn",
    "hell",
)
# Words inside parentheticals that are descriptive prose rather than literal bans.
_PAREN_STOPWORDS = frozenset({
    "e.g.", "eg", "i.e.", "ie", "etc.", "etc", "see", "note", "example",
    "examples", "when", "unless", "except", "only", "never", "always",
})
# Section-heading POV detector, e.g. `# Chapter 5: Title (Hikari)` or `## Part 1 (Yuki)`
_SECTION_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_POV_TAG_RE = re.compile(r"\(([^()]{1,40})\)\s*$")


def _clean_literal_token(raw: str) -> str:
    token = raw.strip().strip("\"'“”‘’`").strip()
    if not token:
        return ""
    if token.lower() in _PAREN_STOPWORDS:
        return ""
    # Strip leading "e.g. " or "like " inside parenthetical lists
    token = re.sub(r"^(?:e\.g\.|eg|like|such\s+as)\s+", "", token, flags=re.IGNORECASE).strip()
    # Accept concise English literal tokens (1–3 words, letters/apostrophes/hyphens)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9' -]{0,24}", token):
        return ""
    if len(token.split()) > 3:
        return ""
    return token


def _extract_literal_bans_from_term(term_text: str) -> Tuple[List[str], bool]:
    """Return (explicit_literal_tokens, no_profanity_flag) from one <term> entry."""
    text = (term_text or "").strip()
    if not text:
        return [], False

    no_profanity = bool(_NO_PROFANITY_RE.search(text))
    if _CONDITIONAL_RULE_RE.search(text):
        return [], no_profanity
    tokens: List[str] = []
    seen: Set[str] = set()

    def add_tok(raw: str) -> None:
        cleaned = _clean_literal_token(raw)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            tokens.append(cleaned)

    # 1. Parenthetical comma-separated lists, e.g. "deprecated EN internet slang (slay, no cap, rizz, lit, vibe)"
    for match in _PAREN_LIST_RE.finditer(text):
        inner = match.group(1)
        if "," in inner or "/" in inner:
            for part in re.split(r"[,/]", inner):
                add_tok(part)
        else:
            # Single parenthetical token only if short (1–2 words)
            cand = inner.strip()
            if len(cand.split()) <= 2:
                add_tok(cand)

    # 2. Explicitly quoted tokens, e.g. "do not use 'senior' or 'bro'"
    for match in _QUOTED_TOKEN_RE.finditer(text):
        add_tok(match.group(1))

    # 3. Bare single-word literal entry (e.g. `<term>vibe</term>`)
    if not tokens and not no_profanity and len(text.split()) == 1:
        add_tok(text)

    return tokens, no_profanity


def parse_forbidden_vocabulary(context_xml: str) -> List[Dict[str, Any]]:
    """Parse per-character forbidden-vocabulary specs from `context.xml`.

    Returns a list of dicts:
    ``{"character": str, "aliases": Set[str], "is_pov": bool,
       "literals": List[str], "no_profanity": bool}``
    Only characters with at least one literal token or `no_profanity=True` are kept.
    """
    if not context_xml:
        return []
    try:
        root = ET.fromstring(context_xml)
    except ET.ParseError:
        return []

    # Never treat locked name_map entries or verbatim_anchor substrings as
    # unconditional forbidden literals (e.g. 'Yami-senpai' in a contextual note).
    locked_canon_lower: Set[str] = set()
    name_map = root.find("name_map")
    if name_map is not None:
        for entry in name_map.findall("entry"):
            en_val = (entry.get("en") or "").strip().lower()
            if en_val:
                locked_canon_lower.add(en_val)
    anchors_el = root.find("verbatim_anchors")
    anchor_texts_lower: List[str] = []
    if anchors_el is not None:
        for anc in anchors_el.findall("anchor"):
            en_text = (anc.findtext("en") or "").strip().lower()
            if en_text:
                anchor_texts_lower.append(en_text)

    specs: List[Dict[str, Any]] = []
    roster = root.find("character_roster")
    if roster is None:
        return []

    for char in roster.findall("character"):
        canonical = (char.get("canonical_name") or "").strip()
        if not canonical:
            continue
        is_pov = str(char.get("is_pov") or "").strip().lower() == "true"
        voice = char.find("voice")
        if voice is None:
            continue
        fv = voice.find("forbidden_vocabulary")
        if fv is None:
            continue

        literals: List[str] = []
        seen_lits: Set[str] = set()
        no_profanity = False
        for term_el in fv.findall("term"):
            lits, np_flag = _extract_literal_bans_from_term(term_el.text or "")
            if np_flag:
                no_profanity = True
            for tok in lits:
                low = tok.lower()
                if low in locked_canon_lower or any(low in anc for anc in anchor_texts_lower):
                    continue
                if low not in seen_lits:
                    seen_lits.add(low)
                    literals.append(tok)

        if not literals and not no_profanity:
            continue

        aliases: Set[str] = {canonical.lower()}
        for part in canonical.split():
            if len(part) >= 2:
                aliases.add(part.lower())
        # Common shortened first-name alias (e.g. Haruhi -> Haru, Ayami -> Aya)
        if len(canonical.split()) >= 2:
            given = canonical.split()[-1].lower()
            aliases.add(given)
            if len(given) >= 4:
                aliases.add(given[:4])
                aliases.add(given[:3])

        specs.append({
            "character": canonical,
            "aliases": aliases,
            "is_pov": is_pov,
            "literals": literals,
            "no_profanity": no_profanity,
        })

    return specs


def parse_active_characters_by_chapter(context_xml: str) -> Dict[str, List[str]]:
    """Parse `{chapter_id: [character_names...]}` from `context.xml`.

    The cast is the union of `<eps_signals>` characters and `<chapter_signals>`
    speakers: the two lists can disagree, and a character missing here would
    have their bans skipped. `<signal>` is the older spelling of the
    `<eps_signals>` child element.
    """
    if not context_xml:
        return {}
    try:
        root = ET.fromstring(context_xml)
    except ET.ParseError:
        return {}
    by_ch: Dict[str, List[str]] = {}
    for path, tags in (
        ("eps_signals/chapter", ("character", "signal")),
        ("chapter_signals/chapter", ("speaker",)),
    ):
        for ch_el in root.iterfind(path):
            cid = (ch_el.get("id") or "").strip()
            if not cid:
                continue
            for el in ch_el:
                if el.tag not in tags:
                    continue
                name = (el.get("character") or el.get("name") or "").strip()
                if name and name not in by_ch.setdefault(cid, []):
                    by_ch[cid].append(name)
    return {cid: names for cid, names in by_ch.items() if names}


def _token_regex(token: str) -> re.Pattern:
    """Whole-word matcher allowing simple English plural `-s` on single-word nouns."""
    escaped = re.escape(token)
    if " " not in token and token.isalpha() and not token.lower().endswith("s"):
        return re.compile(rf"\b{escaped}s?\b", re.IGNORECASE)
    return re.compile(rf"\b{escaped}\b", re.IGNORECASE)


def _split_pov_sections(lines: Sequence[str]) -> List[Tuple[Optional[str], int, List[str]]]:
    """Split chapter lines into `(pov_label_lower_or_none, start_line_1based, section_lines)`."""
    sections: List[Tuple[Optional[str], int, List[str]]] = []
    cur_pov: Optional[str] = None
    cur_start = 1
    cur_lines: List[str] = []

    for idx, line in enumerate(lines, 1):
        m = _SECTION_HEADING_RE.match(line.strip())
        if m:
            tag = _POV_TAG_RE.search(m.group(2))
            if tag:
                if cur_lines:
                    sections.append((cur_pov, cur_start, cur_lines))
                cur_pov = tag.group(1).strip().lower()
                cur_start = idx
                cur_lines = [line]
                continue
        cur_lines.append(line)

    if cur_lines:
        sections.append((cur_pov, cur_start, cur_lines))
    return sections


def _character_matches_name(spec: Dict[str, Any], name: str) -> bool:
    low = (name or "").strip().lower()
    if not low:
        return False
    aliases: Set[str] = spec.get("aliases") or set()
    if low in aliases:
        return True
    return any(part in aliases for part in low.split() if len(part) >= 3)


def check_forbidden_vocabulary(
    en_text: str,
    forbidden_specs: Sequence[Dict[str, Any]],
    *,
    active_characters: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """Scan translated chapter text for `<forbidden_vocabulary>` breaches.

    - Explicit literal ban tokens (e.g. Yuki's `vibe`, `rizz`, `no cap`) are
      checked across the chapter when that character is in `active_characters`
      (or when `active_characters` is omitted), and always inside that
      character's own POV sections.
    - Strict `no_profanity` bans (`she does not swear`) are scoped ONLY to
      sections whose heading declares that character as POV narrator, preventing
      false alarms when a profane character narrates in the same chapter.
    """
    if not en_text or not forbidden_specs:
        return []

    active_list = [str(c).strip() for c in (active_characters or []) if str(c).strip()]
    lines = en_text.replace("\r\n", "\n").split("\n")
    sections = _split_pov_sections(lines)
    findings: List[Dict[str, Any]] = []

    for spec in forbidden_specs:
        char_name = spec["character"]
        is_active = (not active_list) or any(
            _character_matches_name(spec, nm) for nm in active_list
        )
        compiled_literals = [(tok, _token_regex(tok)) for tok in spec.get("literals") or []]
        profanity_rx = (
            re.compile(r"\b(?:" + "|".join(_STRICT_PROFANITY_TOKENS) + r")\b", re.IGNORECASE)
            if spec.get("no_profanity")
            else None
        )

        for pov_label, start_line, sec_lines in sections:
            in_char_pov = pov_label is not None and _character_matches_name(spec, pov_label)

            # Literal bans run if character is active in chapter OR is the section POV
            if compiled_literals and (is_active or in_char_pov):
                for offset, line in enumerate(sec_lines):
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    for tok, rx in compiled_literals:
                        m = rx.search(line)
                        if m:
                            findings.append({
                                "check": "forbidden_vocabulary",
                                "severity": "HIGH",
                                "character": char_name,
                                "term": tok,
                                "line": start_line + offset,
                                "match": m.group(0),
                                "excerpt": stripped[:140],
                            })

            # No-profanity rule runs strictly inside that character's own POV section
            if profanity_rx is not None and in_char_pov:
                for offset, line in enumerate(sec_lines):
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    # Skip quoted dialogue spoken by other characters inside this POV
                    narration_only = _strip_quoted_dialogue(line)
                    m = profanity_rx.search(narration_only)
                    if m:
                        findings.append({
                            "check": "forbidden_vocabulary",
                            "severity": "HIGH",
                            "character": char_name,
                            "term": "no_profanity",
                            "line": start_line + offset,
                            "match": m.group(0),
                            "excerpt": stripped[:140],
                        })

    return findings


# ── 2. Narration `~` / `♪` leak guard ─────────────────────────────────────────

_QUOTED_SPAN_RE = re.compile(r'“[^”\n]*”|"[^"\n]*"|「[^」\n]*」|『[^』\n]*』')
_STRIKETHROUGH_RE = re.compile(r"~~[^~\n]+~~")
_NARRATION_VOICE_PUNCT_RE = re.compile(r"[~～♪♫]")


def _strip_quoted_dialogue(line: str) -> str:
    """Remove quoted dialogue spans and markdown strikethroughs from a single line."""
    cleaned = _STRIKETHROUGH_RE.sub("", line)
    cleaned = _QUOTED_SPAN_RE.sub(" ", cleaned)
    return cleaned


def check_narration_voice_punctuation(en_text: str) -> List[Dict[str, Any]]:
    """Flag `~` or `♪` appearing in narration prose outside quoted dialogue."""
    if not en_text:
        return []
    findings: List[Dict[str, Any]] = []
    for idx, line in enumerate(en_text.replace("\r\n", "\n").split("\n"), 1):
        stripped = line.strip()
        if not stripped:
            continue
        # Skip headings, code fences, scene breaks, and blockquotes (SNS/verse)
        if stripped.startswith(("#", ">", "```", "~~~")) or stripped == "* * *":
            continue
        # Skip multi-line quoted dialogue continuation lines (unbalanced quote on this line)
        if stripped.startswith(("“", '"')) or stripped.endswith(("”", '"')):
            if (stripped.count("“") != stripped.count("”")) or (stripped.count('"') % 2 == 1):
                continue
        narration = _strip_quoted_dialogue(line)
        m = _NARRATION_VOICE_PUNCT_RE.search(narration)
        if m:
            findings.append({
                "check": "narration_voice_punctuation",
                "severity": "LOW",
                "line": idx,
                "symbol": m.group(0),
                "excerpt": stripped[:140],
            })
    return findings


# ── 3. Stray leading-whitespace guard ─────────────────────────────────────────

_LIST_ITEM_RE = re.compile(r"^(?:[-\u2022*]|\d+[.)])\s+")


def check_leading_whitespace(en_text: str) -> List[Dict[str, Any]]:
    """Flag stray leading spaces on standalone prose paragraphs.

    Exempts:
    - Indented continuation lines inside ordered/unordered lists (`1. ...` / `   cont.`)
    - Consecutive multi-line structured blocks where indentation is deliberate layout
    - Blank lines, headings, blockquotes, and code fences
    """
    if not en_text:
        return []
    lines = en_text.replace("\r\n", "\n").split("\n")
    findings: List[Dict[str, Any]] = []

    for idx, line in enumerate(lines):
        if not line or not line[0].isspace() or not line.strip():
            continue
        prev_nonblank = idx > 0 and bool(lines[idx - 1].strip())
        next_nonblank = (idx + 1) < len(lines) and bool(lines[idx + 1].strip())

        # Part of a multi-line structured block or list continuation -> exempt
        if prev_nonblank:
            # Walk up to start of current contiguous block
            top = idx - 1
            while top > 0 and lines[top - 1].strip():
                top -= 1
            if _LIST_ITEM_RE.match(lines[top].strip()) or prev_nonblank:
                continue
        if next_nonblank:
            # Multi-line aligned block opening with indented header
            continue

        # Standalone single-line paragraph with stray leading space!
        findings.append({
            "check": "stray_leading_whitespace",
            "severity": "LOW",
            "line": idx + 1,
            "excerpt": line[:140],
        })

    return findings


def sanitize_leading_whitespace(en_text: str) -> Tuple[str, List[int]]:
    """Deterministically strip stray leading spaces on standalone prose paragraphs only.

    Leaves indented list continuations and multi-line structured blocks untouched.
    Returns `(cleaned_text, fixed_line_numbers_1based)`.
    """
    flagged = {item["line"] for item in check_leading_whitespace(en_text)}
    if not flagged:
        return en_text, []
    lines = en_text.replace("\r\n", "\n").split("\n")
    fixed_lines: List[int] = []
    for idx in sorted(flagged):
        lines[idx - 1] = lines[idx - 1].lstrip(" \t")
        fixed_lines.append(idx)
    return "\n".join(lines), fixed_lines


# ── 4. Mechanical surface smoke check ─────────────────────────────────────────

# High-precision fused function-word compounds that are never valid English words.
_FUSED_WORD_RE = re.compile(
    r"\b("
    r"thereprobably|therewas|therewere|thereis|thereare|"
    r"itwas|thatwas|thiswas|theywere|wewere|youwere|"
    r"couldhave|wouldhave|shouldhave|mighthave|musthave|"
    r"didn['’]tknow|don['’]tknow|can['’]tbelieve|won['’]tbe|"
    r"ofthe|inthe|tothe|onthe|atthe|forthe|withthe|fromthe|"
    r"andthe|butthe|asthe|bythe|isthe|wasthe"
    r")\b",
    re.IGNORECASE,
)
# Standalone fake-out interjection misspelling `psyche` (never flags noun uses like "her psyche").
_PSYCHE_INTERJECTION_RE = re.compile(
    r"(?:^|[\s—–….,“\"(\-])(psyche)([!?,])",
    re.IGNORECASE,
)
_PSYCHE_NOUN_PRE_RE = re.compile(
    r"\b(?:my|your|his|her|its|our|their|the|a|an|human|fragile|damaged|entire|own|collective|inner)\s+psyche\b",
    re.IGNORECASE,
)
# Missing space after sentence-closing punctuation followed immediately by a capitalized word
# (ignores URLs, decimals, abbreviations like U.S.A., ellipses, and closing quotes).
_MISSING_SPACE_AFTER_PUNCT_RE = re.compile(
    r"(?<=[a-z]{2})([.!?])([A-Z][a-z]{2,})\b"
)


def check_mechanical_slips(en_text: str) -> List[Dict[str, Any]]:
    """Flag high-confidence mechanical typos: fused words, missing post-punct spaces, `psyche!`."""
    if not en_text:
        return []
    findings: List[Dict[str, Any]] = []
    for idx, line in enumerate(en_text.replace("\r\n", "\n").split("\n"), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "![", "[ILLUSTRATION:")):
            continue

        for m in _FUSED_WORD_RE.finditer(line):
            findings.append({
                "check": "mechanical_slip",
                "kind": "fused_word",
                "severity": "MEDIUM",
                "line": idx,
                "match": m.group(0),
                "suggestion": "split fused words",
                "excerpt": stripped[:140],
            })

        for m in _MISSING_SPACE_AFTER_PUNCT_RE.finditer(line):
            # Ignore URLs or domain-like spans on the same token
            start = max(0, m.start() - 12)
            window = line[start : m.end() + 6]
            if "http" in window or "www." in window or ".com" in window or ".jp" in window:
                continue
            findings.append({
                "check": "mechanical_slip",
                "kind": "missing_space_after_punct",
                "severity": "MEDIUM",
                "line": idx,
                "match": m.group(0),
                "suggestion": f"{m.group(1)} {m.group(2)}",
                "excerpt": stripped[:140],
            })

        if not _PSYCHE_NOUN_PRE_RE.search(line):
            for m in _PSYCHE_INTERJECTION_RE.finditer(line):
                findings.append({
                    "check": "mechanical_slip",
                    "kind": "homophone_psyche",
                    "severity": "LOW",
                    "line": idx,
                    "match": f"{m.group(1)}{m.group(2)}",
                    "suggestion": f"psych{m.group(2)}",
                    "excerpt": stripped[:140],
                })

    return findings


# ── Top-level entry point & markdown warning renderer ─────────────────────────

def lint_chapter(
    en_text: str,
    *,
    context_xml: str = "",
    forbidden_specs: Optional[Sequence[Dict[str, Any]]] = None,
    chapter_id: str = "",
    active_characters: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Run all PE-4 deterministic lint checks on one translated chapter."""
    specs = (
        list(forbidden_specs)
        if forbidden_specs is not None
        else parse_forbidden_vocabulary(context_xml)
    )
    findings: List[Dict[str, Any]] = []
    findings.extend(
        check_forbidden_vocabulary(en_text, specs, active_characters=active_characters)
    )
    findings.extend(check_narration_voice_punctuation(en_text))
    findings.extend(check_leading_whitespace(en_text))
    findings.extend(check_mechanical_slips(en_text))

    counts: Dict[str, int] = {}
    for item in findings:
        key = str(item.get("check") or "unknown")
        counts[key] = counts.get(key, 0) + 1

    return {
        "check": "chapter_lint",
        "chapter_id": chapter_id,
        "status": "flagged" if findings else "clean",
        "counts": counts,
        "findings": findings,
    }


def format_lint_warnings_markdown(
    volume_id: str,
    chapters_lint: Dict[str, Dict[str, Any]],
) -> str:
    """Format non-empty per-chapter PE-4 lint findings into `QC/lint_warnings.md`."""
    sections: List[str] = []
    for chapter_id in sorted(chapters_lint):
        lint = chapters_lint[chapter_id] or {}
        findings = lint.get("findings") or []
        if not findings:
            continue
        lines = [f"## {chapter_id}"]
        for f in findings:
            check = f.get("check", "lint")
            sev = f.get("severity", "LOW")
            ln = f.get("line", "?")
            detail_parts = []
            if f.get("character"):
                detail_parts.append(f"character={f['character']}")
            if f.get("term"):
                detail_parts.append(f"term={f['term']!r}")
            if f.get("kind"):
                detail_parts.append(f"kind={f['kind']}")
            if f.get("match"):
                detail_parts.append(f"match={f['match']!r}")
            if f.get("symbol"):
                detail_parts.append(f"symbol={f['symbol']!r}")
            if f.get("suggestion"):
                detail_parts.append(f"suggestion={f['suggestion']!r}")
            detail = ", ".join(detail_parts)
            lines.append(f"- **[{sev}]** `{check}` L{ln} ({detail}) — `{f.get('excerpt', '')}`")
        sections.append("\n".join(lines))

    if not sections:
        return ""

    header = (
        f"# Chapter Lint Warnings — {volume_id}\n\n"
        "Advisory findings from the deterministic pre-save / QC chapter lint (PE-4: "
        "POV `<forbidden_vocabulary>`, narration `~`/`♪` leaks, stray leading whitespace, "
        "and mechanical surface slips).\n"
    )
    return header + "\n" + "\n\n".join(sections) + "\n"
