"""Deterministic completeness checks between a chapter's source and its translation.

The companion to verbatim_anchors.py. That module asks "did the locked
*phrases* survive"; this one asks "did the chapter's *structure and bulk*
survive" — the failure class no anchor can catch, because the thing lost was
never a locked phrase to begin with.

Motivating case, volume 6e63bc CHAPTER_04: the shipped English dropped both of
its source's illustration placeholders (``p085.jpg``, ``p121.jpg``) and a short
dialogue exchange, while every anchor the chapter carried was honoured. Nothing
in the pipeline noticed, because nothing in the pipeline was counting. The
advisor could not have caught it either — it is consulted BEFORE drafting and
never sees the finished prose.

Counting is the right instrument here, and counting belongs to code. Asking a
frontier model to certify that nothing is absent from a 30,000-token draft is
both the most expensive way to ask and the least reliable answer available.
"""

from __future__ import annotations

import re
import statistics
from typing import Dict, List, Optional, Sequence

# Markdown image embeds. The pipeline carries illustration placeholders through
# translation verbatim (``![illustration](p085.jpg)``) so the builder can place
# the real asset later; a dropped tag silently loses a page of artwork from the
# finished book.
ILLUSTRATION_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")

# Japanese ranges used for the bulk comparison: kana + CJK ideographs. Latin
# characters, digits and punctuation are excluded so that a chapter heavy with
# romanized names does not skew its own ratio.
_JP_CHAR_RE = re.compile(r"[぀-ゟ゠-ヿ一-鿿]")

# How far a chapter's JP-chars-per-EN-word ratio may stray from the volume's
# own median before it is worth a human's eye. Translation density genuinely
# varies with dialogue-to-narration mix, so this is deliberately loose: it is
# a sentinel for "this chapter lost a chunk", not a style metric.
DEFAULT_RATIO_TOLERANCE = 0.35

# A volume needs at least this many already-translated peers before a median
# means anything. Below it, the check reports `insufficient_peers` rather than
# inventing a baseline from one or two samples.
MIN_PEERS_FOR_RATIO = 3


def illustration_ids(text: str) -> List[str]:
    """Every markdown image target in *text*, in document order."""
    return [match.group(1).strip() for match in ILLUSTRATION_RE.finditer(text or "")]


def check_illustration_parity(jp_source: str, en_text: str) -> Dict[str, object]:
    """Compare illustration placeholders between source and translation.

    Exact parity is required, and order is preserved in the report so a
    reviewer can see *which* plate went missing rather than only how many.
    A chapter whose source carries no illustrations passes trivially.
    """
    jp_ids = illustration_ids(jp_source)
    en_ids = illustration_ids(en_text)
    missing = [asset for asset in jp_ids if asset not in en_ids]
    unexpected = [asset for asset in en_ids if asset not in jp_ids]
    if missing or unexpected or len(jp_ids) != len(en_ids):
        status = "mismatch"
    else:
        status = "confirmed"
    return {
        "check": "illustration_parity",
        "status": status,
        "jp_count": len(jp_ids),
        "en_count": len(en_ids),
        "missing": missing,
        "unexpected": unexpected,
    }


def jp_char_count(text: str) -> int:
    """Kana + ideograph count, excluding latin/digits/punctuation."""
    return len(_JP_CHAR_RE.findall(text or ""))


def en_word_count(text: str) -> int:
    return len((text or "").split())


def length_ratio(jp_source: str, en_text: str) -> Optional[float]:
    """Japanese characters per English word, or None when uncomputable."""
    words = en_word_count(en_text)
    if not words:
        return None
    chars = jp_char_count(jp_source)
    if not chars:
        return None
    return chars / words


def check_length_ratio(
    jp_source: str,
    en_text: str,
    peer_ratios: Sequence[float],
    *,
    tolerance: float = DEFAULT_RATIO_TOLERANCE,
) -> Dict[str, object]:
    """Flag a chapter whose translation bulk departs from the volume's norm.

    A chapter that quietly drops an exchange renders fewer English words for
    the same Japanese, pushing its ratio ABOVE the median. The reverse
    (padding, or a leaked untranslated fragment) pushes it below. Both are
    worth a look, so the band is two-sided.

    This is advisory by design and should not gate a run on its own: a
    legitimately dialogue-dense chapter can sit outside the band innocently.
    It earns its place by being free and by pointing a reviewer at the right
    chapter out of twenty.
    """
    ratio = length_ratio(jp_source, en_text)
    usable = [value for value in peer_ratios if value and value > 0]
    if ratio is None:
        return {"check": "length_ratio", "status": "not_checked", "ratio": None}
    if len(usable) < MIN_PEERS_FOR_RATIO:
        return {
            "check": "length_ratio",
            "status": "insufficient_peers",
            "ratio": round(ratio, 4),
            "peers": len(usable),
        }
    median = statistics.median(usable)
    deviation = abs(ratio - median) / median if median else 0.0
    return {
        "check": "length_ratio",
        "status": "outlier" if deviation > tolerance else "confirmed",
        "ratio": round(ratio, 4),
        "median": round(median, 4),
        "deviation": round(deviation, 4),
        "tolerance": tolerance,
        "peers": len(usable),
    }


# Output shape. Motivating case, volume db2f34 CHAPTER_13 (gemini-4-argon): the
# answer carried English planning text before the chapter, a code fence and a
# self-review after it, then the whole chapter again with its H1 welded onto the
# end of a sentence -- 64.8 % of the file was not translation, yet every anchor
# held and the illustration count matched. Unlike the length ratio, every rule
# below tests a hard output contract (one H1 = `# ` + title_en on the first
# line, nothing else around the chapter), so a hit is a defect, not a hunch,
# and it blocks.
_H1_LINE_RE = re.compile(r"(?m)^#(?!#)[ \t]+\S")
# A heading welded onto the previous sentence. Only after sentence-closing
# punctuation, so prose such as "written in C# over a weekend" never counts.
_H1_GLUED_RE = re.compile(r"(?<=[.!?…”’)\]])#(?!#)[ \t]+\S")
_CODE_FENCE_RE = re.compile(r"(?m)^[ \t]*(```|~~~)")
# A duplicated body is a long run of consecutive paragraphs that recurs in the
# same order. Measured across 371 chapters on disk: the longest legitimate run
# (refrains, re-told passages, repeated silent beats) was 4 paragraphs; the
# db2f34 CH13 duplicate was 122. Scattered repeats of single paragraphs, which
# sources do use, never count.
_DUPLICATE_RUN_MIN = 12
_RUN_SEED_MIN_CHARS = 20


def _longest_repeated_run(paragraphs: Sequence[str]) -> int:
    positions: Dict[str, List[int]] = {}
    for index, para in enumerate(paragraphs):
        if len(para) >= _RUN_SEED_MIN_CHARS:
            positions.setdefault(para, []).append(index)
    best = 0
    total = len(paragraphs)
    for indexes in positions.values():
        for a, first in enumerate(indexes):
            for second in indexes[a + 1:]:
                run = 0
                while second + run < total and first + run < second and paragraphs[first + run] == paragraphs[second + run]:
                    run += 1
                best = max(best, run)
    return best


def check_output_shape(en_text: str, title_en: Optional[str] = None) -> Dict[str, object]:
    """The chapter is the translation and nothing else.

    ``problems`` block: no H1 first, H1 count other than one (a heading welded
    onto a sentence counts), a code fence, a duplicated body. ``warnings`` do
    not: with *title_en*, a first line other than ``# `` + title_en (usually an
    added "Chapter N:" label) is a cosmetic breach that a paid re-translation
    is the wrong price for. Without a title (no context entry, or a pending
    one) only the structural rules apply.
    """
    text = (en_text or "").replace("\r\n", "\n")
    problems: List[str] = []
    warnings: List[str] = []
    lines = [line for line in text.split("\n") if line.strip()]
    first = lines[0].rstrip() if lines else ""
    if not _H1_LINE_RE.match(first):
        problems.append("content before the H1 (first non-blank line is not a heading)")
    elif title_en and first != f"# {title_en}":
        warnings.append(f"first line is not '# ' + title_en ({first[:80]!r})")
    h1_total = len(_H1_LINE_RE.findall(text)) + len(_H1_GLUED_RE.findall(text))
    if h1_total != 1:
        problems.append(f"{h1_total} H1 headings (exactly one required)")
    if _CODE_FENCE_RE.search(text):
        problems.append("code fence in chapter output")
    paragraphs = [para.strip() for para in text.split("\n\n") if para.strip()]
    run = _longest_repeated_run(paragraphs)
    if run >= _DUPLICATE_RUN_MIN:
        problems.append(f"{run} consecutive paragraphs repeated verbatim (duplicated body)")
    return {
        "check": "output_shape",
        "status": "mismatch" if problems else "confirmed",
        "problems": problems,
        "warnings": warnings,
    }


def parse_chapter_titles(context_xml: str) -> Dict[str, str]:
    """``chapter_titles_en`` → {chapter id: title_en}; pending or empty entries
    are omitted, so callers fall back to the title-less shape check."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(context_xml or "")
    except ET.ParseError:
        return {}
    titles: Dict[str, str] = {}
    for node in root.iter("chapter_title"):
        chapter_id = (node.get("id") or "").strip()
        title = (node.findtext("title_en") or "").strip()
        if chapter_id and title and title.lower() != "pending":
            titles[chapter_id] = title
    return titles


def structural_blocking_reasons(rows: Sequence[Dict[str, object]]) -> List[str]:
    """Blocking reasons from structural rows. Illustration parity and output
    shape block; the length ratio stays advisory (see check_length_ratio)."""
    reasons: List[str] = []
    for row in rows:
        if str(row.get("status") or "") != "mismatch":
            continue
        if row.get("check") == "illustration_parity":
            reasons.append(
                f"illustration parity: source has {row.get('jp_count')}, output has {row.get('en_count')}; "
                f"missing={row.get('missing')} unexpected={row.get('unexpected')}"
            )
        elif row.get("check") == "output_shape":
            reasons.append("output shape: " + "; ".join(str(p) for p in (row.get("problems") or [])))
    return reasons


def structural_report(
    jp_source: str,
    en_text: str,
    peer_ratios: Sequence[float] = (),
    *,
    tolerance: float = DEFAULT_RATIO_TOLERANCE,
    title_en: Optional[str] = None,
) -> List[Dict[str, object]]:
    """Every structural check for one chapter, as reportable rows."""
    return [
        check_illustration_parity(jp_source, en_text),
        check_length_ratio(jp_source, en_text, peer_ratios, tolerance=tolerance),
        check_output_shape(en_text, title_en=title_en),
    ]
