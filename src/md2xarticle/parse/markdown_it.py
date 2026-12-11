from __future__ import annotations

import re

from markdown_it import MarkdownIt

from md2xarticle.model import Document, Heading, MermaidBlock, TableBlock
from md2xarticle.parse.base import MarkdownParser
from md2xarticle.shape.captions import figure_caption
from md2xarticle.shape.comments import strip_html_comments

_FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?\n)(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.DOTALL)
def _key(name: str) -> re.Pattern[str]:
    return re.compile(rf"^{name}:[ \t]*(.+?)[ \t]*$", re.MULTILINE)


_TITLE = _key("title")
_SUBTITLE = _key("subtitle")


def _value(pattern: re.Pattern[str], front: str) -> str | None:
    m = pattern.search(front)
    if not m:
        return None
    value = m.group(1)
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value or None


def _split_front_matter(text: str) -> tuple[str | None, str | None, str, int]:
    """Return (title, subtitle, body, number of lines removed)."""
    m = _FRONT_MATTER.match(text)
    if not m:
        return None, None, text, 0
    front = m.group(1)
    removed = m.group(0).count("\n")
    return _value(_TITLE, front), _value(_SUBTITLE, front), text[m.end():], removed


def _inline_text(token) -> str:
    if token.type in {"text", "code_inline"}:
        return token.content
    if token.type in {"softbreak", "hardbreak"}:
        return " "
    if not token.children:
        return ""
    return "".join(_inline_text(child) for child in token.children)


def _heading_text(token) -> str:
    return " ".join(_inline_text(token).split())


def _headings(tokens, offset: int) -> tuple[Heading, ...]:
    headings: list[Heading] = []
    seen_content = False
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type == "heading_open":
            level = int(tok.tag[1:])
            text = ""
            if i + 1 < n and tokens[i + 1].type == "inline":
                text = _heading_text(tokens[i + 1])
            start = tok.map[0] if tok.map is not None else 0
            headings.append(
                Heading(
                    level=level,
                    text=text,
                    line=offset + start + 1,
                    preceded_by_content=seen_content,
                )
            )
            seen_content = False
            i += 1
            continue
        if tok.type in {"heading_close", "inline"} or tok.type.endswith("_close") or tok.hidden:
            i += 1
            continue
        if tok.nesting >= 0:
            seen_content = True
        i += 1
    return tuple(headings)



def _all_italic(token) -> bool:
    """True when one emphasis run covers the whole paragraph: ``*...*`` or ``_..._``."""
    children = [c for c in (token.children or []) if not (c.type == "text" and not c.content.strip())]
    if len(children) < 3 or children[0].type != "em_open" or children[-1].type != "em_close":
        return False
    depth = 0
    for i, child in enumerate(children):
        if child.type == "em_open":
            depth += 1
        elif child.type == "em_close":
            depth -= 1
            if depth == 0 and i != len(children) - 1:
                return False
        elif child.type in {"softbreak", "hardbreak"}:
            return False
    return True


def _is_mermaid_fence(token) -> bool:
    if token.type != "fence":
        return False
    info = token.info.strip().split(maxsplit=1)
    return bool(info and info[0].lower() == "mermaid")


def _mermaid_blocks(tokens, offset: int) -> tuple[MermaidBlock, ...]:
    """Mermaid fences plus the caption/anchor context around each one."""
    events: list[tuple[str, str | None, object | None]] = []
    italic: set[int] = set()  # indexes of paragraph events that are all italic
    depth = 0
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type == "heading_open" and depth == 0:
            text = ""
            if i + 1 < n and tokens[i + 1].type == "inline":
                text = _heading_text(tokens[i + 1])
            events.append(("heading", text, None))
            i += 1
            continue
        if _is_mermaid_fence(tok):
            # Fences inside list items or blockquotes are diagrams too; they
            # take no anchor or Figure caption from the surrounding text.
            events.append(("mermaid" if depth == 0 else "nested", None, tok))
            i += 1
            continue
        if tok.type == "paragraph_open" and depth == 0:
            text = ""
            if i + 1 < n and tokens[i + 1].type == "inline":
                text = _heading_text(tokens[i + 1])
                if _all_italic(tokens[i + 1]):
                    italic.add(len(events))
            events.append(("paragraph", text, None))
            i += 1
            continue
        if tok.type == "html_block" and depth == 0 and not strip_html_comments(tok.content).strip():
            i += 1  # a comment is dropped from the article, so it separates nothing
            continue
        if tok.nesting == 1:
            if tok.type == "table_open" and depth == 0:
                events.append(("other", None, None))  # a table is not an anchor paragraph
            depth += 1
        elif tok.nesting == -1:
            depth = max(0, depth - 1)
        elif depth == 0 and tok.type not in {"heading_close", "inline", "paragraph_close"}:
            # A top-level fence, code block, list already opened, hr, etc.
            if tok.type != "fence" or not _is_mermaid_fence(tok):
                if tok.type not in {"html_inline"}:
                    # Only record a real block token, not leftover inlines.
                    if tok.type in {"fence", "code_block", "html_block", "hr"} or tok.type.endswith("_open"):
                        events.append(("other", None, None))
        i += 1

    blocks: list[MermaidBlock] = []
    last_heading: str | None = None
    for idx, (kind, text, tok) in enumerate(events):
        if kind == "heading":
            last_heading = text or None
            continue
        if kind not in ("mermaid", "nested") or tok is None or tok.map is None:
            continue
        line = offset + tok.map[0] + 2
        if kind == "nested":
            blocks.append(
                MermaidBlock(index=len(blocks) + 1, source=tok.content, line=line, nearest_heading=last_heading)
            )
            continue
        prev_kind, prev_text, _ = events[idx - 1] if idx else ("other", None, None)
        next_kind, next_text, _ = events[idx + 1] if idx + 1 < len(events) else ("other", None, None)
        anchor = prev_text if prev_kind == "paragraph" and prev_text else None
        figure = next_text if next_kind == "paragraph" and figure_caption(next_text) else None
        italic_line = next_text if next_kind == "paragraph" and not figure and (idx + 1) in italic else None
        blocks.append(
            MermaidBlock(
                index=len(blocks) + 1,
                source=tok.content,
                line=line,
                anchor_text=anchor,
                figure_text=figure,
                italic_text=italic_line or None,
                nearest_heading=last_heading,
            )
        )
    return tuple(blocks)


def _tables(tokens, offset: int) -> tuple[TableBlock, ...]:
    """Every table, in reading order, with its cells as Markdown source text."""
    tables: list[TableBlock] = []
    last_heading: str | None = None
    rows: list[list[str]] | None = None
    start = 0
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open":
            text = _heading_text(tokens[i + 1]) if i + 1 < len(tokens) else ""
            last_heading = text or None
        elif tok.type == "table_open":
            rows = []
            start = offset + (tok.map[0] if tok.map else 0) + 1
        elif rows is not None and tok.type == "tr_open":
            rows.append([])
        elif rows is not None and tok.type == "inline" and rows:
            rows[-1].append(" ".join(tok.content.split()))
        elif tok.type == "table_close" and rows is not None:
            tables.append(
                TableBlock(
                    index=len(tables) + 1,
                    cells=tuple(tuple(r) for r in rows),
                    line=start,
                    nearest_heading=last_heading,
                )
            )
            rows = None
    return tuple(tables)


class MarkdownItParser(MarkdownParser):
    """markdown-it-py (CommonMark). Front matter is read for ``title`` and ``subtitle``."""

    name = "markdown-it"

    def __init__(self) -> None:
        self._md = MarkdownIt("commonmark").enable("table")

    def parse(self, text: str) -> Document:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if text.startswith("\ufeff"):
            text = text[1:]
        title, subtitle, body, offset = _split_front_matter(text)
        tokens = self._md.parse(body)
        return Document(
            title=title,
            subtitle=subtitle,
            blocks=_mermaid_blocks(tokens, offset),
            headings=_headings(tokens, offset),
            tables=_tables(tokens, offset),
        )
