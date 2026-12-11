"""Issue 34: in flatten mode, a block inside a list item stays inside its <li>.

Synthetic fixtures only. The output must be valid HTML (a <ul>/<ol> holds only
<li> children) so an editor that rebuilds lists on import cannot split the list
and restart the numbering.
"""

from __future__ import annotations

from html.parser import HTMLParser

import pytest

from md2xarticle.parse.markdown_it import MarkdownItParser
from md2xarticle.write.html import FLATTEN, NEST, HtmlArticle, HtmlOptions, render_body

MODES = [FLATTEN, NEST]
VOID = {"br", "hr", "meta", "img"}


class _ListChildren(HTMLParser):
    """Records every element that is a direct child of a <ul> or <ol>."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.bad: list[tuple[str, str]] = []
        self.top_items: list[int] = []  # <li> count per top-level list
        self._list_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        parent = self.stack[-1] if self.stack else None
        if parent in ("ul", "ol") and tag != "li":
            self.bad.append((parent, tag))
        if tag in ("ul", "ol"):
            self._list_depth += 1
            if self._list_depth == 1:
                self.top_items.append(0)
        if tag == "li" and self._list_depth == 1:
            self.top_items[-1] += 1
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag in self.stack:
            while self.stack:
                popped = self.stack.pop()
                if popped in ("ul", "ol"):
                    self._list_depth -= 1
                if popped == tag:
                    break


def check(lines: list[str]) -> _ListChildren:
    parser = _ListChildren()
    parser.feed("\n".join(lines))
    return parser


def body(text: str, mode: str) -> list[str]:
    return render_body(HtmlArticle(text, MarkdownItParser().parse(text)), HtmlOptions(nested_lists=mode))


# --- blockquote inside a list item -------------------------------------------


@pytest.mark.parametrize("mode", MODES)
def test_blockquote_in_ordered_item_stays_in_li(mode):
    lines = body("1. Step one.\n   > quoted text\n2. Step two.\n", mode)
    assert lines == [
        "<ol>",
        "<li>Step one.",
        "<blockquote>",
        "<p>quoted text</p>",
        "</blockquote>",
        "</li>",
        "<li>Step two.</li>",
        "</ol>",
    ]


@pytest.mark.parametrize("mode", MODES)
def test_blockquote_in_bullet_item_stays_in_li(mode):
    lines = body("- a\n  > q\n- b\n", mode)
    assert lines == ["<ul>", "<li>a", "<blockquote>", "<p>q</p>", "</blockquote>", "</li>",
                     "<li>b</li>", "</ul>"]


# --- code block and nested list inside list items ----------------------------


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "text",
    [
        "1. one\n\n   ```\n   code\n   ```\n2. two\n",
        "- one\n\n  ```\n  code\n  ```\n- two\n",
    ],
)
def test_code_block_in_item_stays_in_li(text, mode):
    lines = body(text, mode)
    code = lines.index("<pre><code>code</code></pre>")
    assert lines[code - 1].startswith("<li>one") and not lines[code - 1].endswith("</li>")
    assert lines[code + 1] == "</li>"
    assert check(lines).bad == []


def test_nested_list_still_flattens_after_the_item():
    text = "1. one\n   - sub\n     > q\n2. two\n"
    assert body(text, FLATTEN) == [
        "<ol>",
        "<li>one</li>",
        "<li>\u2013 sub",
        "<blockquote>",
        "<p>q</p>",
        "</blockquote>",
        "</li>",
        "<li>two</li>",
        "</ol>",
    ]
    assert body(text, NEST) == [
        "<ol>",
        "<li>one",
        "<ul>",
        "<li>sub",
        "<blockquote>",
        "<p>q</p>",
        "</blockquote>",
        "</li>",
        "</ul>",
        "</li>",
        "<li>two</li>",
        "</ol>",
    ]


def test_flatten_puts_item_blocks_before_its_flattened_sub_items():
    # Decided: in flatten mode the item's own blocks stay in its <li>; its
    # flattened sub-items follow that <li>, even when the source has the
    # sub-list first.
    text = "1. one\n   - sub\n\n   > q\n2. two\n"
    assert body(text, FLATTEN) == [
        "<ol>",
        "<li>one",
        "<blockquote>",
        "<p>q</p>",
        "</blockquote>",
        "</li>",
        "<li>\u2013 sub</li>",
        "<li>two</li>",
        "</ol>",
    ]


def test_nest_keeps_source_order_of_blocks_and_sub_lists():
    text = "1. one\n   - a\n\n   > q\n\n   - b\n2. two\n"
    assert body(text, NEST) == [
        "<ol>",
        "<li>one",
        "<ul>", "<li>a</li>", "</ul>",
        "<blockquote>", "<p>q</p>", "</blockquote>",
        "<ul>", "<li>b</li>", "</ul>",
        "</li>",
        "<li>two</li>",
        "</ol>",
    ]


# --- numbering continuity and validity ---------------------------------------

MIXED = (
    "1. one\n   > q\n"
    "2. two\n\n   ```\n   c\n   ```\n"
    "3. three\n   - sub\n"
    "4. four\n"
)


@pytest.mark.parametrize("mode", MODES)
def test_ordered_list_is_one_valid_list_with_every_item(mode):
    lines = body(MIXED, mode)
    result = check(lines)
    assert result.bad == []
    assert lines.count("<ol>") == 1 and lines.count("</ol>") == 1
    # four source items, plus the flattened sub-item in flatten mode
    assert result.top_items == [5 if mode == FLATTEN else 4]
    assert "<ol start=" not in "\n".join(lines)


@pytest.mark.parametrize("mode", MODES)
def test_ordered_list_start_is_kept_with_blocks_in_items(mode):
    lines = body("3. three\n   > q\n4. four\n", mode)
    assert lines[0] == '<ol start="3">'
    assert check(lines).bad == []
