#!/usr/bin/env python3
"""List lines that a volume repeats in a later chapter.

    python scripts/echo_report.py <volume_id> [--print]

A line quoted again is usually meant to be recognised: a promise, a wound, an
earlier boast thrown back. Chapters translated apart from each other cannot see
that, so each gives the line its own English. This finds the repeats in the
Japanese and says which ones no verbatim anchor covers yet.

Reads work/<volume_id>/JP and context.xml. Writes work/<volume_id>/QC/echo_report.md,
or only prints with --print. No model calls, and it never edits context.xml.
"""

from __future__ import annotations

import argparse
import bisect
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.Deepseek.common.config import WORK_DIR  # noqa: E402
from src.Deepseek.common.verbatim_anchors import parse_anchors  # noqa: E402
from src.Deepseek.translator.context_manager import load_context_xml  # noqa: E402

MIN_CHARS = 10  # shorter sentences repeat by chance (そうだな、ありがとう)
MIN_RUN = 16  # part of a sentence must be longer than that to count
REFRAIN_CHAPTERS = 4  # in this many chapters it is a catchphrase, not a callback

_RUBY = re.compile(r"\{[^}]*\}")
_AFTERWORD = re.compile(r"^#+\s*(?:あとがき|後書き)", re.MULTILINE)
_SPLIT = re.compile(r"(?<=[。！？!?」』])|(?=[「『])")
_EDGES = "「」『』（）()〈〉。、！？!?…‥―─～〜・*＊#"


@dataclass
class Chapter:
    id: str
    text: str  # the story, one source line per line, without spaces or ruby
    starts: List[int]  # offset in text where each line begins
    numbers: List[int]  # that line's number in the file
    sentences: Set[str]

    def line(self, offset: int) -> int:
        return self.numbers[bisect.bisect_right(self.starts, offset) - 1]


@dataclass
class Echo:
    parts: List[str]
    places: Dict[str, int]  # chapter id -> line, in reading order
    anchored: bool = False

    @property
    def text(self) -> str:
        return " / ".join(self.parts)

    @property
    def kind(self) -> str:
        if len(self.places) >= REFRAIN_CHAPTERS:
            return "refrain"
        return "passage" if len(self.parts) > 1 else "line"


def _clean(text: str) -> str:
    return re.sub(r"\s", "", _RUBY.sub("", text))


def read_chapter(chapter_id: str, raw: str) -> Chapter:
    afterword = _AFTERWORD.search(raw)  # often sits at the end of the last chapter
    text, starts, numbers, sentences = "", [], [], set()
    for number, line in enumerate(raw[: afterword.start() if afterword else None].splitlines(), 1):
        line = _clean(line)
        if not line or line.startswith(("#", "![", "[ILLUSTRATION")):
            continue
        starts.append(len(text))
        numbers.append(number)
        sentences.update(piece.strip(_EDGES) for piece in _SPLIT.split(line))
        text += line + "\n"
    return Chapter(chapter_id, text, starts, numbers, {s for s in sentences if len(s) >= MIN_CHARS})


def _shared_texts(chapters: List[Chapter]) -> Set[str]:
    """Every whole sentence, or long run of one, that two chapters have in common."""
    index = defaultdict(list)
    for number, chapter in enumerate(chapters):
        for at in range(len(chapter.text) - MIN_CHARS + 1):
            gram = chapter.text[at : at + MIN_CHARS]
            if "\n" not in gram:
                index[gram].append((number, at))
    shared: Set[str] = set()
    for places in index.values():
        for position, (i, p) in enumerate(places):
            one = chapters[i].text
            for j, q in places[position + 1 :]:
                two = chapters[j].text
                # Start only where the match cannot be extended to the left.
                if i == j or (p and q and one[p - 1] == two[q - 1] != "\n"):
                    continue
                length = MIN_CHARS
                while one[p + length] == two[q + length] != "\n":
                    length += 1
                whole = chapters[i].sentences | chapters[j].sentences
                pieces = (piece.strip(_EDGES) for piece in _SPLIT.split(one[p : p + length]))
                shared.update(s for s in pieces if s in whole or len(s) >= MIN_RUN)
    # A held scream (あああああ) is not a line.
    return {s for s in shared if re.search(r"[ぁ-ん]", s) and len(set(s)) > 4}


def find_echoes(chapters: List[Chapter], anchors: Iterable[str] = ()) -> List[Echo]:
    """Text that a later chapter repeats, joined where it repeats line by line."""
    anchors = [a for a in (_clean(a).strip(_EDGES) for a in anchors) if a]
    kept: Dict[str, Dict[str, int]] = {}  # text -> chapter id -> offset
    for text in sorted(_shared_texts(chapters), key=lambda t: (-len(t), t)):
        offsets = {c.id: at for c in chapters if (at := c.text.find(text)) >= 0}
        # A shorter text earns its own entry only by reaching another chapter.
        if not any(text in longer and offsets.keys() <= found.keys() for longer, found in kept.items()):
            kept[text] = offsets

    by_id = {c.id: c for c in chapters}
    order = {c.id: n for n, c in enumerate(chapters)}
    echoes: List[Echo] = []
    last: Dict[str, int] = {}
    for text, offsets in sorted(kept.items(), key=lambda kv: next((order[c], at) for c, at in kv[1].items())):
        lines = {c: by_id[c].line(at) for c, at in offsets.items()}
        anchored = any(a in text or text in a for a in anchors)
        if echoes and last.keys() == lines.keys() and all(0 <= lines[c] - last[c] <= 6 for c in lines):
            echoes[-1].parts.append(text)
            echoes[-1].anchored = echoes[-1].anchored or anchored
        else:
            echoes.append(Echo([text], lines, anchored))
        last = lines
    # A long shared passage matters most, then a long line.
    return sorted(echoes, key=lambda e: (e.kind == "refrain", -sum(map(len, e.parts))))


def render(volume_id: str, echoes: List[Echo], anchor_count: int) -> str:
    open_echoes = [e for e in echoes if not e.anchored]
    lines = [
        f"# Echo report: {volume_id}",
        "",
        f"{len(echoes)} repeat(s) across chapters. {len(echoes) - len(open_echoes)} touch one of the "
        f"{anchor_count} verbatim anchor(s); {len(open_echoes)} do not.",
        "",
        "A repeat is a place to look, not a verdict. Stock phrases repeat too. Where the reader should "
        "recognise the line, give both places the same English, or add an anchor before translating.",
    ]
    for title, kind in (
        ("Passages (two or more lines together)", "passage"),
        ("Single lines", "line"),
        (f"Refrains (in {REFRAIN_CHAPTERS} or more chapters)", "refrain"),
    ):
        group = [e for e in echoes if e.kind == kind]
        if not group:
            continue
        lines += ["", f"## {title}", ""]
        for echo in group:
            text = echo.text if len(echo.text) <= 160 else echo.text[:160] + "…"
            first, *later = (f"{chapter} L{line}" for chapter, line in echo.places.items())
            mark = " (anchored)" if echo.anchored else ""
            lines.append(f"- **{first}** → {', '.join(later)}{mark}\n  {text}")
    return "\n".join(lines) + "\n"


def report(volume: Path) -> Tuple[List[Echo], str]:
    files = sorted((volume / "JP").glob("*.md"))
    if not files:
        raise FileNotFoundError(f"no Japanese chapters in {volume / 'JP'}")
    chapters = [read_chapter(f.stem, f.read_text(encoding="utf-8")) for f in files]
    anchors = [a.jp for a in parse_anchors(load_context_xml(volume))]
    echoes = find_echoes(chapters, anchors)
    return echoes, render(volume.name, echoes, len(anchors))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("volume_id", help="folder name in work/")
    parser.add_argument("--print", action="store_true", dest="only_print", help="print the report; write nothing")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    volume = WORK_DIR / args.volume_id
    try:
        echoes, text = report(volume)
    except FileNotFoundError as exc:
        print(f"Cannot run: {exc}")
        return 2
    if args.only_print:
        print(text)
        return 0
    path = volume / "QC" / "echo_report.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    uncovered = sum(not e.anchored for e in echoes)
    print(f"{len(echoes)} repeat(s), {uncovered} without an anchor. Report: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
