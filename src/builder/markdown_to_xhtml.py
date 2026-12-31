"""
Markdown to XHTML Converter - Industry Standard OEBPS Format.

Converts translated markdown content to XHTML paragraphs with proper
XML escaping, illustration handling, and formatting.

Path convention: Uses OEBPS standard paths (../Images/)
"""

import re
from typing import Dict, List, Optional, Tuple
from html import escape

try:
    from smartypants import smartypants, Attr
    SMARTYPANTS_AVAILABLE = True
except ImportError:
    SMARTYPANTS_AVAILABLE = False
    Attr = None

from src.Deepseek.common.config import SCENE_BREAK_MARKER, ILLUSTRATION_PLACEHOLDER_PATTERN, MARKDOWN_IMAGE_PATTERN
from .config import COLLAPSE_BLANK_LINES, BLANK_LINE_FREQUENCY, get_epub_version

# The EPUB semantic carried by a verse container. Presentation is deliberately
# NOT part of this: the CSS hook stays class="poem" in every volume, because a
# song and a poem are set on the page identically. Only the machine-readable
# type differs, and a volume of lyrics should not announce itself to a reading
# system as a book of poems. The builder resolves this from the volume's
# <translation_policy> before conversion; anything unrecognised is refused
# rather than written into the markup.
VERSE_EPUB_TYPES = ("z3998:poem", "z3998:song", "z3998:verse")
_DEFAULT_VERSE_EPUB_TYPE = "z3998:poem"
_verse_epub_type = _DEFAULT_VERSE_EPUB_TYPE


def set_verse_epub_type(value: Optional[str]) -> str:
    """Set the verse container semantic. Returns the value actually in force."""
    global _verse_epub_type
    candidate = (value or "").strip()
    _verse_epub_type = (
        candidate if candidate in VERSE_EPUB_TYPES else _DEFAULT_VERSE_EPUB_TYPE
    )
    return _verse_epub_type


def get_verse_epub_type() -> str:
    return _verse_epub_type


# Industry-standard image path (OEBPS format)
IMAGES_PATH = "../Images"

# Footnote patterns
CUSTOM_FOOTNOTE_MARKER_RE = re.compile(r"\(\*\)")
MARKDOWN_FOOTNOTE_MARKER_RE = re.compile(r"\[\^([^\]]+)\]")
MARKDOWN_FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]]+)\]:\s*(.+)$")
CUSTOM_FOOTNOTE_DEF_COLON_RE = re.compile(r"^\*\*\*(.+?):\*\*\s*(.+?)\*$")
CUSTOM_FOOTNOTE_DEF_SEP_RE = re.compile(r"^\*\*\*(.+?)\*\*\s*(?:[:：]|[-–—])\s*(.+?)\*$")
NOTEREF_PLACEHOLDER_RE = re.compile(r"__NOTEREF_(\d+)__")
STANDALONE_BR_RE = re.compile(r"^<br\s*/?>$", re.IGNORECASE)

# Structured-block markers. A paragraph that is nothing but an HTML comment
# is a production note and must never reach the reader as text; a run of
# "- " or "1. " lines is a real list.
HTML_COMMENT_ONLY_RE = re.compile(r"^<!--(.*?)-->$", re.DOTALL)
BULLET_ITEM_RE = re.compile(r"^[-\u2022]\s+")
NUMBERED_ITEM_RE = re.compile(r"^\d+[.)]\s+")

# A body-level ATX sub-heading (## through ######) — e.g. a scene/episode
# title embedded partway through a chapter. The chapter's own H1 is handled
# separately upstream and never reaches this converter; anything matching
# here is real structural content and must become a semantic heading, not
# silently vanish or get flattened into an ordinary <p>.
ATX_HEADING_RE = re.compile(r"^(#{2,6})\s+(.+)$")

# SNS / LINE messaging detection inside markdown blockquotes.
_SNS_OPEN_QUOTES = ('“', '"', '「', '『')
_SNS_CLOSE_QUOTES = ('”', '"', '」', '』')
# Lines ending in sentence-terminal / beat-ending punctuation keep an explicit
# `<br/>` inside a chat bubble (e.g. "I'm fine. / I'll see her home."); lines
# ending mid-clause (a bare word or comma) reflow smoothly with a space so
# narrow mobile & 300 PPI e-reader columns never strand awkward single-word orphans.
_SNS_HARD_BREAK_END_RE = re.compile(r"[.!?…~～—–:♪♫][”\"’'」』)\]]*$")
_SNS_META_RE = re.compile(
    r"^(?:\*?(?:Read(?:\s+\d+)?|Seen(?:\s+by\s+\S+)?|Delivered|Sent|Typing\.{0,3}|"
    r"Missed\s+call|Call\s+ended|Sticker|Stamp|Photo|Image|Video|Voice\s+message)"
    r"(?:\s+\d{1,2}:\d{2}(?:\s*[AaPp]\.?[Mm]\.?)?)?\*?"
    r"|\[?\d{1,2}:\d{2}(?:\s*[AaPp]\.?[Mm]\.?)?\]?"
    r"|[—–-]{1,3}\s*(?:Today|Yesterday|Mon|Tue|Wed|Thu|Fri|Sat|Sun|\d{1,2}/\d{1,2})\s*[—–-]{1,3})$",
    re.IGNORECASE,
)
_SNS_TIMESTAMP_PREFIX_RE = re.compile(
    r"^(?:\[(\d{1,2}:\d{2}(?:\s*[AaPp]\.?[Mm]\.?)?)\]|(\d{1,2}:\d{2}(?:\s*[AaPp]\.?[Mm]\.?)?))\s+(.+)$"
)
_SNS_BOLD_SENDER_INLINE_RE = re.compile(r"^\*\*([^*\n]{1,32}?)\s*[:：]\*\*\s*(.+)$")
_SNS_BOLD_SENDER_OUTSIDE_RE = re.compile(r"^\*\*([^*\n]{1,32}?)\*\*\s*[:：]\s*(.+)$")
_SNS_PLAIN_SENDER_INLINE_RE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9 _.'-]{0,24}?)\s*:\s+([“\"「『].+|.+)$"
)
_SNS_STANDALONE_SENDER_RE = re.compile(
    r"^(?:\*\*([^*\n]{1,32})\*\*|\[([^\]\n]{1,32})\])(?:\s+\[?(\d{1,2}:\d{2}(?:\s*[AaPp]\.?[Mm]\.?)?)\]?)?$"
)


class MarkdownToXHTML:
    """Converts markdown content to XHTML paragraph format."""

    @staticmethod
    def _is_blockquote_para(para: str) -> bool:
        stripped = para.lstrip()
        return stripped.startswith(">") and not stripped.startswith(">>")

    @staticmethod
    def _coalesce_blockquote_paragraphs(paragraphs: List[str]) -> List[str]:
        """
        Group consecutive blockquote entries into a single multi-line block.

        Callers that still split markdown line-by-line (e.g. legacy MCP tools or
        direct tests) pass each `> ...` line as a separate list element. Merging
        adjacent blockquote lines here guarantees identical `<div class="poem">`,
        `<div class="sns-thread">`, and `<blockquote class="blockquote">` output
        regardless of how the caller chunked the markdown.
        """
        coalesced: List[str] = []
        bq_buf: List[str] = []

        for para in paragraphs:
            if para != "<blank>" and MarkdownToXHTML._is_blockquote_para(para):
                bq_buf.append(para)
            else:
                if bq_buf:
                    coalesced.append("\n".join(bq_buf))
                    bq_buf = []
                coalesced.append(para)

        if bq_buf:
            coalesced.append("\n".join(bq_buf))

        return coalesced

    @staticmethod
    def convert_paragraphs(paragraphs: List[str]) -> List[str]:
        """
        Convert a list of paragraphs to XHTML <p> tags.

        Args:
            paragraphs: List of paragraph strings (including "<blank>" markers)

        Returns:
            List of XHTML paragraph strings
        """
        xhtml_paragraphs = []

        for para in MarkdownToXHTML._coalesce_blockquote_paragraphs(paragraphs):
            xhtml_para = MarkdownToXHTML._convert_single_paragraph(para)
            if xhtml_para:
                xhtml_paragraphs.append(xhtml_para)

        return xhtml_paragraphs

    @staticmethod
    def _convert_single_paragraph(para: str, skip_illustrations: bool = False) -> str:
        """
        Convert a single paragraph to XHTML.

        Args:
            para: Single paragraph string
            skip_illustrations: If True, skip illustration placeholders

        Returns:
            XHTML paragraph tag or empty string
        """
        if para == "<blank>":
            return '<p><br/></p>'

        # Check for standalone illustration placeholder (block-level)
        stripped = para.strip()
        if STANDALONE_BR_RE.match(stripped):
            return '<p class="lyric-break"><br/></p>'

        if MarkdownToXHTML._is_illustration_placeholder(stripped):
            if skip_illustrations:
                return ""
            else:
                return MarkdownToXHTML._convert_illustration_placeholder(stripped)

        # Check for scene break marker
        if stripped == SCENE_BREAK_MARKER:
            return '<p class="section-break">◆</p>'

        # Markdown blockquote support:
        # - Lyric blocks in memoir chapters use: > *line*
        # - SNS/LINE chat threads use: > “message” (or sender/timestamp/meta lines)
        # - Other blockquotes are rendered as semantic quoted prose blocks.
        # ">>" opens a message-board post reference (">>8"), not a nested
        # quotation. Routing it to the blockquote path would set a reply as a
        # quote; nothing in this pipeline nests blockquotes.
        if stripped.startswith(">") and not stripped.startswith(">>"):
            return MarkdownToXHTML._convert_blockquote_block(para)

        # A paragraph that is only an HTML comment is an editorial or
        # production note. Escaping it prints "<!-- illustration: ... -->" to
        # the reader, so keep it as a real comment: preserved in the file,
        # invisible in the book.
        comment = HTML_COMMENT_ONLY_RE.match(stripped)
        if comment:
            return "<!--%s-->" % comment.group(1).replace("--", "-")

        # A body-level ATX sub-heading (## and deeper) — always single-line,
        # so this must be checked before the multi-line structured-block path.
        heading = ATX_HEADING_RE.match(stripped)
        if heading:
            level = len(heading.group(1))
            heading_text = MarkdownToXHTML._render_inline_markdown(heading.group(2).strip())
            return f'<h{level}>{heading_text}</h{level}>'

        # Multi-line paragraphs carry deliberate structure (see below).
        block_lines = [ln for ln in para.split("\n") if ln.strip()]
        if len(block_lines) > 1 and "<img" not in para:
            return MarkdownToXHTML._convert_structured_block(block_lines)

        # Check if paragraph contains inline image tags (normalize and preserve them)
        if '<img' in para and 'src=' in para:
            para = MarkdownToXHTML._normalize_inline_images(para)
            # Wrap in paragraph if not already wrapped
            if para.startswith('<img'):
                return f'<p class="illustration">{para}</p>'
            return para

        escaped_content = MarkdownToXHTML._render_inline_markdown(para)

        return f'<p>{escaped_content}</p>'

    @staticmethod
    def _is_verse_line(body: str) -> bool:
        """True when a blockquote line is italicized verse, excluding SNS read-receipt tokens."""
        if not (body.startswith("*") and body.endswith("*") and len(body) > 2):
            return False
        if body.startswith("**") and body.endswith("**"):
            return False
        if _SNS_META_RE.match(body):
            return False
        return True

    @staticmethod
    def _parse_sns_inline_prefix(body: str) -> Tuple[Optional[str], Optional[str], str]:
        """
        Extract optional (sender, timestamp, message_body) from one SNS line.

        Handles:
        - `[19:42] Haru: Hey!` / `19:42 **Haru:** Hey!`
        - `**Haru:** “Where are you?”` / `**Haru**: “Where are you?”`
        - `Haru: “Where are you?”`
        """
        ts: Optional[str] = None
        rest = body

        ts_match = _SNS_TIMESTAMP_PREFIX_RE.match(rest)
        if ts_match:
            ts = (ts_match.group(1) or ts_match.group(2) or "").strip()
            rest = ts_match.group(3).strip()

        for rx in (_SNS_BOLD_SENDER_INLINE_RE, _SNS_BOLD_SENDER_OUTSIDE_RE):
            m = rx.match(rest)
            if m:
                return m.group(1).strip(), ts, m.group(2).strip()

        plain = _SNS_PLAIN_SENDER_INLINE_RE.match(rest)
        if plain:
            sender = plain.group(1).strip()
            # Avoid misclassifying generic prose labels like "Note:" or "Location:"
            if sender.lower() not in {"note", "warning", "caution", "tip", "ps", "p.s.", "location", "date", "time", "subject", "title"}:
                return sender, ts, plain.group(2).strip()

        return None, ts, rest

    @staticmethod
    def _is_sns_blockquote(stripped_bodies: List[str]) -> bool:
        """
        Detect whether a non-verse blockquote block represents an SNS / LINE chat thread.

        Triggers when at least one non-empty line carries chat/text-message structure:
        quoted message text (`“...”` / `"..."` / `「...」` / `『...』`), a speaker prefix
        (`**Haru:** ...`, `Haru: ...`), a timestamp prefix (`[19:42] ...`), a standalone
        sender header (`**Haru**` / `[Haru]`), or a read-receipt/status marker (`*Read*`).
        """
        non_empty = [b for b in stripped_bodies if b]
        if not non_empty:
            return False

        for body in non_empty:
            if body.startswith(_SNS_OPEN_QUOTES):
                return True
            if _SNS_META_RE.match(body):
                return True
            if _SNS_STANDALONE_SENDER_RE.match(body):
                return True
            sender, ts, _ = MarkdownToXHTML._parse_sns_inline_prefix(body)
            if sender is not None or ts is not None:
                return True

        return False

    @staticmethod
    def _render_sns_thread(stripped_bodies: List[str], epub3: bool) -> str:
        """
        Render an SNS / LINE chat thread into semantic HTML5/XHTML5 bubbles.

        - Bare `>` lines split distinct message bubbles.
        - Wrapped multi-line messages stay inside one `<div class="sns-message">`
          with `<br/>` preserving intentional line breaks.
        - Adjacent complete quoted utterances without a bare `>` (previous line
          closed a quote and next line opens a new quote) also start a new bubble.
        - Speaker headers (`**Haru:**`, `[19:42] Haru:`) and read receipts
          (`*Read*`, `*Read 3*`) receive dedicated semantic classes.
        """
        messages: List[Dict[str, object]] = []
        current: Optional[Dict[str, object]] = None

        def flush_current() -> None:
            nonlocal current
            if current is not None and (
                current["lines"] or current["meta"] or current["sender"]
            ):
                messages.append(current)
            current = None

        def ensure_current() -> Dict[str, object]:
            nonlocal current
            if current is None:
                current = {"sender": None, "time": None, "lines": [], "meta": []}
            return current

        for body in stripped_bodies:
            if not body:
                flush_current()
                continue

            # Standalone read-receipt / timestamp / status line
            if _SNS_META_RE.match(body):
                if current is not None and (current["lines"] or current["sender"]):
                    current["meta"].append(body)
                else:
                    messages.append({"sender": None, "time": None, "lines": [], "meta": [body], "standalone_meta": True})
                continue

            # Standalone sender header line (e.g. `> **Haru**` or `> [Haru] 19:42`)
            hdr = _SNS_STANDALONE_SENDER_RE.match(body)
            if hdr:
                flush_current()
                cur = ensure_current()
                cur["sender"] = (hdr.group(1) or hdr.group(2) or "").strip()
                cur["time"] = hdr.group(3).strip() if hdr.group(3) else None
                continue

            # Inline sender/timestamp prefix (e.g. `> **Haru:** “Hey!”`)
            sender, ts, msg_body = MarkdownToXHTML._parse_sns_inline_prefix(body)
            if sender is not None or ts is not None:
                flush_current()
                cur = ensure_current()
                cur["sender"] = sender
                cur["time"] = ts
                if msg_body:
                    cur["lines"].append(msg_body)
                continue

            # Adjacent complete quoted message without a bare `>` separator
            if (
                current is not None
                and current["lines"]
                and body.startswith(_SNS_OPEN_QUOTES)
                and str(current["lines"][-1]).endswith(_SNS_CLOSE_QUOTES)
            ):
                flush_current()

            cur = ensure_current()
            cur["lines"].append(body)

        flush_current()

        if not messages:
            return ""

        thread_attrs = ' role="region" aria-label="Messages"' if epub3 else ""
        parts = [f'<div class="sns-thread"{thread_attrs}>']
        for msg in messages:
            if msg.get("standalone_meta"):
                for meta in msg["meta"]:
                    parts.append(
                        f'  <p class="sns-meta">{MarkdownToXHTML._render_inline_markdown(str(meta))}</p>'
                    )
                continue

            parts.append('  <div class="sns-message">')
            sender = msg.get("sender")
            ts = msg.get("time")
            if sender or ts:
                hdr_bits = []
                if sender:
                    hdr_bits.append(
                        f'<span class="sns-sender">{MarkdownToXHTML._render_inline_markdown(str(sender))}</span>'
                    )
                if ts:
                    hdr_bits.append(
                        f'<span class="sns-time">{MarkdownToXHTML._render_inline_markdown(str(ts))}</span>'
                    )
                parts.append(f'    <p class="sns-header">{" ".join(hdr_bits)}</p>')

            msg_lines = msg.get("lines") or []
            if msg_lines:
                joined_parts: List[str] = []
                for idx_ln, raw_ln in enumerate(msg_lines):
                    raw_str = str(raw_ln)
                    rendered_ln = MarkdownToXHTML._render_inline_markdown(raw_str)
                    if idx_ln > 0:
                        prev_raw = str(msg_lines[idx_ln - 1]).rstrip()
                        sep = "<br/>" if _SNS_HARD_BREAK_END_RE.search(prev_raw) else " "
                        joined_parts.append(sep)
                    joined_parts.append(rendered_ln)
                parts.append(f'    <p class="sns-line">{"".join(joined_parts)}</p>')

            for meta in msg.get("meta") or []:
                parts.append(
                    f'    <p class="sns-meta">{MarkdownToXHTML._render_inline_markdown(str(meta))}</p>'
                )
            parts.append('  </div>')

        parts.append('</div>')
        return "\n".join(parts)

    @staticmethod
    def _convert_blockquote_line(stripped: str, epub3: bool = False) -> str:
        """
        Convert a single markdown blockquote line for verse or legacy fallback.
        - `> *...*` => lyric line
        - `>`      => stanza/quote break
        - other    => quoted prose line
        """
        block = stripped[1:].strip()
        if not block:
            return '<p class="lyric-break"><br/></p>'

        rendered = MarkdownToXHTML._render_inline_markdown(block)

        if MarkdownToXHTML._is_verse_line(block):
            verse_type = ' epub:type="z3998:verse"' if epub3 else ""
            return f'<p class="lyric"{verse_type}>{rendered}</p>'

        return f'<p class="blockquote">{rendered}</p>'

    @staticmethod
    def _convert_blockquote_block(block: str) -> str:
        """
        Convert a contiguous markdown blockquote block into semantic XHTML.

        Routes cleanly by content type:
        1. Verse (`> *line*`) -> `<div class="poem">` (with `epub:type` in EPUB3)
        2. SNS / LINE / chat threads (`> “message”`, sender/timestamp/meta lines)
           -> `<div class="sns-thread">` containing grouped `<div class="sns-message">`
           bubbles with `<br/>` line breaks and optional header/meta styling
        3. Plain literary blockquotes -> `<blockquote class="blockquote">` with
           `<p class="blockquote">` paragraphs separated on bare `>` lines

        `epub:type` and ARIA attributes are emitted for EPUB3 only so EPUB2
        (XHTML 1.1 DTD) stays strictly valid.
        """
        epub3 = get_epub_version() == "EPUB3"
        raw_lines = [raw.strip() for raw in block.splitlines() if raw.strip()]
        if not raw_lines:
            return ""

        bq_bodies: List[str] = []
        non_bq_lines: List[str] = []
        for stripped in raw_lines:
            if stripped.startswith(">") and not stripped.startswith(">>"):
                bq_bodies.append(stripped[1:].strip())
            else:
                non_bq_lines.append(stripped)

        if not bq_bodies:
            return "\n".join(
                f'<p>{MarkdownToXHTML._render_inline_markdown(ln)}</p>'
                for ln in non_bq_lines
            )

        non_empty_bodies = [b for b in bq_bodies if b]
        has_verse = bool(non_empty_bodies) and all(
            MarkdownToXHTML._is_verse_line(b) for b in non_empty_bodies
        )

        # 1. Verse / song lyrics
        if has_verse:
            lines = [
                MarkdownToXHTML._convert_blockquote_line(
                    f"> {b}" if b else ">", epub3
                )
                for b in bq_bodies
            ]
            for ln in non_bq_lines:
                lines.append(f'<p>{MarkdownToXHTML._render_inline_markdown(ln)}</p>')
            poem_type = ' epub:type="%s"' % get_verse_epub_type() if epub3 else ""
            body = "\n".join("  " + line for line in lines)
            return f'<div class="poem"{poem_type}>\n{body}\n</div>'

        # 2. SNS / LINE / text-message thread
        if MarkdownToXHTML._is_sns_blockquote(bq_bodies):
            rendered_blocks = [MarkdownToXHTML._render_sns_thread(bq_bodies, epub3)]
            for ln in non_bq_lines:
                rendered_blocks.append(
                    f'<p>{MarkdownToXHTML._render_inline_markdown(ln)}</p>'
                )
            return "\n".join(b for b in rendered_blocks if b)

        # 3. Plain literary blockquote (group consecutive lines into <p class="blockquote">)
        quote_paras: List[List[str]] = []
        cur_para: List[str] = []
        for b in bq_bodies:
            if not b:
                if cur_para:
                    quote_paras.append(cur_para)
                    cur_para = []
            else:
                cur_para.append(b)
        if cur_para:
            quote_paras.append(cur_para)

        out = ['<blockquote class="blockquote">']
        for qp in quote_paras:
            joined = "<br/>".join(
                MarkdownToXHTML._render_inline_markdown(ln) for ln in qp
            )
            out.append(f'  <p class="blockquote">{joined}</p>')
        out.append('</blockquote>')
        for ln in non_bq_lines:
            out.append(f'<p>{MarkdownToXHTML._render_inline_markdown(ln)}</p>')
        return "\n".join(out)

    @staticmethod
    def _convert_structured_block(lines: List[str]) -> str:
        """
        Render a multi-line paragraph as the structure it actually is.

        Prose in this pipeline arrives one paragraph per line, so a paragraph
        that still contains newlines is never soft-wrapped text. Across the
        whole library every such block is deliberate: an in-world notebook, a
        message-board post and its header line, a crafting inventory, a cast
        roster, a letter's dateline and signature, a word-game grid whose
        columns line up. An unadorned <p> collapses all of them into one
        running line, which destroys the only thing that made them readable.

        Lists become real lists (folding indented continuation lines into their
        parent `<li>`). Everything else keeps its line breaks, and leading spaces
        are preserved as non-breaking spaces because in an aligned block the
        indentation IS the content.
        """
        def _parse_list_with_continuations(pattern: re.Pattern) -> Optional[List[List[str]]]:
            if not lines or not pattern.match(lines[0].strip()):
                return None
            grouped: List[List[str]] = []
            for ln in lines:
                stripped_ln = ln.strip()
                if pattern.match(stripped_ln):
                    grouped.append([pattern.sub("", stripped_ln, count=1)])
                elif (ln.startswith(" ") or ln.startswith("\t")) and grouped:
                    grouped[-1].append(stripped_ln)
                else:
                    return None
            return grouped

        bullet_items = _parse_list_with_continuations(BULLET_ITEM_RE)
        numbered_items = None if bullet_items else _parse_list_with_continuations(NUMBERED_ITEM_RE)

        if bullet_items or numbered_items:
            tag = "ul" if bullet_items else "ol"
            raw_items = bullet_items if bullet_items else numbered_items
            items = [
                "  <li>%s</li>"
                % "<br/>".join(
                    MarkdownToXHTML._render_inline_markdown(part) for part in item_parts
                )
                for item_parts in raw_items
            ]
            return '<%s class="doc-list">\n%s\n</%s>' % (tag, "\n".join(items), tag)

        rendered = []
        for ln in lines:
            indent = len(ln) - len(ln.lstrip(" "))
            body = MarkdownToXHTML._render_inline_markdown(ln.strip())
            rendered.append(("&#160;" * indent) + body)
        return '<p class="note">%s</p>' % "<br/>\n".join(rendered)

    @staticmethod
    def _render_inline_markdown(content: str) -> str:
        """Render one inline markdown fragment to escaped XHTML-safe HTML."""
        if re.search(r'!\[gaiji\]\([^)]+\)', content):
            content = MarkdownToXHTML._convert_inline_gaiji(content)

        if SMARTYPANTS_AVAILABLE:
            stacked_quotes = []
            stacked_pattern = re.compile(r'"{3,}([^"]+)"{3,}')

            def protect_stacked(match):
                stacked_quotes.append(match.group(0))
                return f"__STACKED_{len(stacked_quotes)-1}__"

            content = stacked_pattern.sub(protect_stacked, content)
            content = smartypants(content, Attr.q | Attr.D | Attr.e)
            for idx, original in enumerate(stacked_quotes):
                content = content.replace(f"__STACKED_{idx}__", original)

        escaped_content = content.replace('&', '&amp;')
        escaped_content = escaped_content.replace('&amp;#', '&#')
        escaped_content = escaped_content.replace('<', '&lt;')
        escaped_content = escaped_content.replace('>', '&gt;')

        return MarkdownToXHTML._convert_markdown_formatting(escaped_content)

    @staticmethod
    def _normalize_inline_images(para: str) -> str:
        """
        Normalize existing img tags to OEBPS standard paths.
        
        Converts EN translation inline images to proper EPUB format:
        - Updates path from ../image/ to ../Images/
        - Updates class from 'fit' to 'insert'
        
        Args:
            para: Paragraph text containing img tags
            
        Returns:
            Normalized paragraph text
        """
        # Update path from ../image/ to ../Images/
        para = re.sub(
            r'src="\.\./image/([^"]+)"',
            r'src="../Images/\1"',
            para
        )
        # Update class from 'fit' to 'insert'
        para = re.sub(
            r'class="fit"',
            r'class="insert"',
            para
        )
        return para

    @staticmethod
    def _convert_inline_gaiji(text: str) -> str:
        """Convert inline `![gaiji](filename)` markdown to XHTML gaiji image tags."""
        return re.sub(
            r'!\[gaiji\]\(([^)]+)\)',
            lambda m: f'<img class="gaiji" src="{IMAGES_PATH}/{m.group(1)}" alt=""/>',
            text
        )

    @staticmethod
    def _convert_markdown_formatting(text: str) -> str:
        """
        Convert markdown formatting to HTML tags.

        Converts:
        - **bold** to <strong>bold</strong>
        - *italic* to <em>italic</em>

        Args:
            text: Text with markdown formatting

        Returns:
            Text with HTML tags
        """
        # Convert **bold** to <strong>bold</strong>
        text = re.sub(r'\*\*([^*]+?)\*\*', r'<strong>\1</strong>', text)

        # Convert *italic* to <em>italic</em>
        text = re.sub(r'(?<!\*)\*(?!\*)([^*]+?)(?<!\*)\*(?!\*)', r'<em>\1</em>', text)

        return text

    @staticmethod
    def _is_illustration_placeholder(text: str) -> bool:
        """Check if text contains an illustration placeholder (legacy or markdown format)."""
        # Legacy format: [ILLUSTRATION: filename]
        if re.search(ILLUSTRATION_PLACEHOLDER_PATTERN, text):
            return True
        # Markdown format: ![illustration](filename) or ![gaiji](filename)
        if re.search(MARKDOWN_IMAGE_PATTERN, text):
            return True
        return False

    @staticmethod
    def _convert_illustration_placeholder(text: str) -> str:
        """Convert illustration placeholder to XHTML img tag."""
        # Try legacy format first: [ILLUSTRATION: filename]
        match = re.search(ILLUSTRATION_PLACEHOLDER_PATTERN, text)
        if match:
            filename = match.group(1)
            return f'<p class="illustration"><img class="insert" src="{IMAGES_PATH}/{filename}" alt=""/></p>'
        
        # Try markdown format: ![alt](filename)
        match = re.search(MARKDOWN_IMAGE_PATTERN, text)
        if match:
            alt_type = match.group(1)  # 'illustration', 'gaiji', or ''
            filename = match.group(2)
            
            if alt_type == 'gaiji':
                # Gaiji: inline character - no wrapper paragraph, just the img
                # Will be embedded inline within surrounding text
                return f'<img class="gaiji" src="{IMAGES_PATH}/{filename}" alt=""/>'
            else:
                # Regular illustration - full block with wrapper
                return f'<p class="illustration"><img class="insert" src="{IMAGES_PATH}/{filename}" alt=""/></p>'
        
        return ""

    @staticmethod
    def convert_to_xhtml_string(paragraphs: List[str]) -> str:
        """
        Convert paragraphs to a single XHTML content string.

        Args:
            paragraphs: List of paragraph strings

        Returns:
            Concatenated XHTML paragraphs as string
        """
        filtered_paragraphs = MarkdownToXHTML._collapse_blank_lines(paragraphs)
        processed_paragraphs, footnotes = MarkdownToXHTML._prepare_footnotes(filtered_paragraphs)

        xhtml_paragraphs = MarkdownToXHTML.convert_paragraphs(processed_paragraphs)
        xhtml_content = '\n      '.join(xhtml_paragraphs)
        if footnotes:
            xhtml_content = MarkdownToXHTML._inject_noteref_links(xhtml_content, footnotes)
            footnotes_html = MarkdownToXHTML._build_footnotes_section(footnotes)
            if xhtml_content:
                return f"{xhtml_content}\n      {footnotes_html}"
            return footnotes_html

        return xhtml_content

    @staticmethod
    def _prepare_footnotes(paragraphs: List[str]) -> Tuple[List[str], List[Dict[str, str]]]:
        """Parse footnote definitions and inject noteref placeholders."""
        custom_marker_total = 0
        markdown_ref_ids = set()

        for para in paragraphs:
            if para == "<blank>":
                continue
            if MARKDOWN_FOOTNOTE_DEF_RE.match(para.strip()):
                continue
            custom_marker_total += len(CUSTOM_FOOTNOTE_MARKER_RE.findall(para))
            markdown_ref_ids.update(MARKDOWN_FOOTNOTE_MARKER_RE.findall(para))

        custom_defs: List[str] = []
        markdown_defs: Dict[str, str] = {}
        kept: List[str] = []

        prev_had_custom_marker = False
        for para in paragraphs:
            if para == "<blank>":
                kept.append(para)
                continue

            stripped = para.strip()
            md_def = MARKDOWN_FOOTNOTE_DEF_RE.match(stripped)
            if md_def:
                note_id = md_def.group(1).strip()
                if note_id in markdown_ref_ids:
                    markdown_defs[note_id] = md_def.group(2).strip()
                    prev_had_custom_marker = False
                    continue

            custom_def = CUSTOM_FOOTNOTE_DEF_COLON_RE.match(stripped) or CUSTOM_FOOTNOTE_DEF_SEP_RE.match(stripped)
            # Only collect a custom definition if the immediately preceding non-blank
            # paragraph contained a (*) marker — prevents orphan definitions (e.g. a
            # bold note without a marker) from shifting all subsequent footnotes.
            if custom_def and prev_had_custom_marker and len(custom_defs) < custom_marker_total:
                label = custom_def.group(1).strip().rstrip(":")
                body = custom_def.group(2).strip()
                custom_defs.append(f"{label}: {body}")
                prev_had_custom_marker = False
                continue

            prev_had_custom_marker = bool(CUSTOM_FOOTNOTE_MARKER_RE.search(stripped))
            kept.append(para)

        notes: List[Dict[str, str]] = []
        custom_index = 0
        output_paragraphs: List[str] = []

        for para in kept:
            if para == "<blank>":
                output_paragraphs.append(para)
                continue

            def markdown_ref_repl(match: re.Match) -> str:
                note_id = match.group(1).strip()
                note_text = markdown_defs.get(note_id)
                if not note_text:
                    return match.group(0)
                idx = len(notes) + 1
                notes.append({"number": str(idx), "text": note_text})
                return f"__NOTEREF_{idx}__"

            rendered = MARKDOWN_FOOTNOTE_MARKER_RE.sub(markdown_ref_repl, para)

            def custom_ref_repl(match: re.Match) -> str:
                nonlocal custom_index
                if custom_index >= len(custom_defs):
                    return match.group(0)
                idx = len(notes) + 1
                note_text = custom_defs[custom_index]
                custom_index += 1
                notes.append({"number": str(idx), "text": note_text})
                return f"__NOTEREF_{idx}__"

            rendered = CUSTOM_FOOTNOTE_MARKER_RE.sub(custom_ref_repl, rendered)
            output_paragraphs.append(rendered)

        return output_paragraphs, notes

    @staticmethod
    def _inject_noteref_links(xhtml_content: str, footnotes: List[Dict[str, str]]) -> str:
        """Replace `__NOTEREF_n__` placeholders with XHTML note reference links."""
        epub3 = get_epub_version() == "EPUB3"

        def repl(match: re.Match) -> str:
            num = int(match.group(1))
            if num < 1 or num > len(footnotes):
                return match.group(0)
            note_id = f"fn-{num}"
            ref_id = f"fnref-{num}"
            if epub3:
                return (
                    f'<a id="{ref_id}" class="noteref" href="#{note_id}" epub:type="noteref">[{num}]</a>'
                )
            return f'<a id="{ref_id}" class="noteref" href="#{note_id}">[{num}]</a>'

        return NOTEREF_PLACEHOLDER_RE.sub(repl, xhtml_content)

    @staticmethod
    def _build_footnotes_section(footnotes: List[Dict[str, str]]) -> str:
        """Build XHTML footnote section appended to the chapter body."""
        epub3 = get_epub_version() == "EPUB3"
        section_open = '<section class="footnotes" epub:type="footnotes">' if epub3 else '<section class="footnotes">'
        lines = [section_open, '        <h2>Notes</h2>', '        <ol class="footnote-list">']

        for item in footnotes:
            num = int(item["number"])
            note_id = f"fn-{num}"
            ref_id = f"fnref-{num}"
            note_html = MarkdownToXHTML._render_inline_markdown(item["text"])
            if epub3:
                lines.append(
                    '          '
                    + f'<li id="{note_id}" class="footnote-item" epub:type="footnote">'
                    + f'<p>{note_html} <a class="footnote-backref" href="#{ref_id}" aria-label="Back to text">↩</a></p>'
                    + '</li>'
                )
            else:
                lines.append(
                    '          '
                    + f'<li id="{note_id}" class="footnote-item">'
                    + f'<p>{note_html} <a class="footnote-backref" href="#{ref_id}" aria-label="Back to text">↩</a></p>'
                    + '</li>'
                )

        lines.extend(['        </ol>', '      </section>'])
        return "\n".join(lines)

    @staticmethod
    def _collapse_blank_lines(paragraphs: List[str]) -> List[str]:
        """
        Collapse consecutive <blank> markers to reduce visual breaks.
        Swallows the first blank line (standard paragraph separator) 
        but keeps subsequent ones as explicit breaks.

        Args:
            paragraphs: List of paragraph strings

        Returns:
            Filtered list with fewer <blank> markers
        """
        if not COLLAPSE_BLANK_LINES:
            return paragraphs

        filtered = []
        blank_run = 0

        for para in paragraphs:
            if para == "<blank>":
                blank_run += 1
                # Swallow the first blank line in any run
                # Keep any subsequent ones
                if blank_run > 1:
                    filtered.append(para)
            else:
                blank_run = 0
                filtered.append(para)

        return filtered

    @staticmethod
    def escape_xml_content(text: str) -> str:
        """Escape XML special characters in text content."""
        return escape(text)


def convert_paragraphs_to_xhtml(paragraphs: List[str], skip_illustrations: bool = False) -> str:
    """
    Main function to convert markdown paragraphs to XHTML.

    Args:
        paragraphs: List of paragraph strings
        skip_illustrations: If True, skip illustration placeholders

    Returns:
        XHTML content string
    """
    if skip_illustrations:
        xhtml_paragraphs = []
        for para in paragraphs:
            if para == "<blank>":
                xhtml_paragraphs.append('<p><br/></p>')
            elif not MarkdownToXHTML._is_illustration_placeholder(para):
                xhtml_para = MarkdownToXHTML._convert_single_paragraph(para, skip_illustrations=True)
                if xhtml_para:
                    xhtml_paragraphs.append(xhtml_para)
        return '\n      '.join(xhtml_paragraphs)
    else:
        return MarkdownToXHTML.convert_to_xhtml_string(paragraphs)


def extract_illustrations_from_paragraphs(paragraphs: List[str]) -> List[str]:
    """
    Extract illustration filenames from paragraph list.

    Args:
        paragraphs: List of paragraph strings

    Returns:
        List of illustration filenames
    """
    illustrations = []

    for para in paragraphs:
        match = re.search(ILLUSTRATION_PLACEHOLDER_PATTERN, para)
        if match:
            filename = match.group(1)
            illustrations.append(filename)

    return illustrations
