#!/usr/bin/env python3
"""Show a volume's foreign names, or change one before translation.

    python scripts/name_sheet.py <volume_id>
    python scripts/name_sheet.py <volume_id> --set "フレン=Fren" --set "リル=Lil"

Prep writes the sheet to work/<volume_id>/NAME_SHEET.md. --set replaces the
English in context.xml, the brief, and the English titles in the manifest, keeps a backup of
context.xml, and refreshes the sheet. It stops once a chapter is translated,
because the finished chapters would keep the old name. No model calls.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Tuple
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.Deepseek.common.atomic_io import atomic_write_json  # noqa: E402
from src.Deepseek.common.config import WORK_DIR  # noqa: E402
from src.Deepseek.common.foreign_names import SHEET, foreign_names, render_sheet  # noqa: E402

_NAME = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’.\- ]*")
# Never edited: the record of other spellings, and the paths in the file's head.
_UNTOUCHED = re.compile(r'(\s(?:alt|printed)="[^"]*"|<mtls_project_context\b[^>]*>|<opf_metadata\b.*?</opf_metadata>)', re.S)


class ChangeRefused(ValueError):
    """A change that cannot be made safely."""


def _word_pairs(old: str, new: str) -> List[Tuple[str, str]]:
    """What to replace. Matching parts are changed one by one, so that a new
    surname also reaches the places that use the surname alone."""
    olds, news = old.split(), new.split()
    if len(olds) == len(news):
        return [(a, b) for a, b in zip(olds, news) if a != b]
    return [(old, new)]


def _replace(text: str, pairs: List[Tuple[str, str]]) -> Tuple[str, int]:
    count = 0
    for old, new in pairs:
        text, n = re.subn(rf"(?<![A-Za-zÀ-ÿ]){re.escape(old)}(?![A-Za-zÀ-ÿ])", lambda _: new, text)
        count += n
    return text, count


def change_name(context: str, jp: str, new: str) -> Tuple[str, str, int, List[Tuple[str, str]]]:
    """The edited context.xml, the old English, how many places changed, and the pairs."""
    names = {n.jp: n for n in foreign_names(ET.fromstring(context))}
    if jp not in names:
        raise ChangeRefused(f"{jp} is not a foreign name in this volume. Known: {', '.join(names) or 'none'}")
    if not _NAME.fullmatch(new):
        raise ChangeRefused(f"{new!r} is not a usable spelling: Latin letters, spaces, hyphens, and apostrophes only")
    old = names[jp].en
    pairs, count = _word_pairs(old, new), 0
    pieces = _UNTOUCHED.split(context)
    for i in range(0, len(pieces), 2):
        pieces[i], n = _replace(pieces[i], [(escape(a), escape(b)) for a, b in pairs])
        count += n
    context = "".join(pieces)

    def mark(match: re.Match) -> str:
        tag = re.sub(r'\sbasis="[^"]*"', "", match.group(0))
        others = re.search(r'\salt="([^"]*)"', tag)
        kept = [x.strip() for x in (others.group(1) if others else "").split(";")]
        kept = [x for x in dict.fromkeys([*kept, escape(old)]) if x and x != escape(new)]
        tag = re.sub(r'\salt="[^"]*"', "", tag)
        return re.sub(r"\s*(/?>)$", rf' basis="chosen" alt="{"; ".join(kept)}"\1', tag)

    if ET.fromstring(context).get("schema_version") == "2.0":  # a translator reads a 1.0 file as it is
        context = re.sub(rf'<entry\b[^>]*\sjp="{re.escape(jp)}"[^>]*>', mark, context, count=1)
    ET.fromstring(context)  # never write a file that does not parse
    return context, old, count, pairs


def _source(volume: Path) -> str:
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted((volume / "JP").glob("*.md")))


def _read(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def apply(volume: Path, changes: List[str]) -> List[str]:
    translated = sorted((volume / "EN").glob("*.md"))
    if translated:
        raise ChangeRefused(
            f"{len(translated)} chapter(s) are already translated. Changing the name here would leave the old one in them.")
    path = volume / "context.xml"
    original = context = _read(path)
    report, everything = [], []
    for change in changes:
        jp, sign, new = (part.strip() for part in change.partition("="))
        if "＝" in change and not _NAME.fullmatch(new):  # ジェラルト＝ドレイク=Gerald Drake
            jp, sign, new = (part.strip() for part in change.rpartition("="))
        if not (jp and sign and new):
            raise ChangeRefused(f'write each change as "フレン=Fren", not {change!r}')
        context, old, count, pairs = change_name(context, jp, new)
        everything += pairs
        report.append(f"{jp}: {old} -> {new}, {count} place(s) in context.xml")
    backup = volume / f"context_{datetime.now():%Y%m%d}_backup.xml"
    if not backup.exists():
        _write(backup, original)
    _write(path, context)
    brief = volume / "TRANSLATION_BRIEF.md"
    if brief.exists():
        after, count = _replace(_read(brief), everything)
        if count:
            _write(brief, after)
            report.append(f"{brief.name}: {count} place(s)")
    manifest_path = volume / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(_read(manifest_path))
        titles = manifest.get("metadata_en")  # the rest of the manifest holds file names
        after, count = _replace(json.dumps(titles, ensure_ascii=False), everything)
        if titles and count:
            manifest["metadata_en"] = json.loads(after)
            atomic_write_json(manifest_path, manifest)
            report.append(f"{manifest_path.name}: {count} place(s) in the English titles")
    report.append(f"Backup: {backup.name}. Running prep again would bring the old spelling back.")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("volume_id", help="folder name in work/")
    parser.add_argument("--set", action="append", default=[], metavar='"JP=English"', help="change a name; repeatable")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    volume = WORK_DIR / args.volume_id
    try:
        if args.set:
            print("\n".join(apply(volume, args.set)) + "\n")
        sheet = render_sheet(volume.name, ET.fromstring(_read(volume / "context.xml")), _source(volume))
    except (FileNotFoundError, ChangeRefused, ET.ParseError) as exc:
        print(f"Cannot run: {exc}")
        return 2
    if sheet is None:
        print("This volume has no foreign names.")
        return 0
    if args.set or not (volume / SHEET).exists():
        _write(volume / SHEET, sheet)
    print(sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
