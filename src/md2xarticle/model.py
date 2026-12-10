"""Plain data passed between the pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class MermaidBlock:
    """One fenced Mermaid block.

    ``index`` is 1-based in reading order. ``line`` is the 1-based line in the
    Markdown file where the diagram source starts (the line after the fence).
    """

    index: int
    source: str
    line: int
    # Filled by the parser for captions and markers:
    anchor_text: str | None = None  # paragraph immediately before the block
    figure_text: str | None = None  # following "Figure:" line, if any
    italic_text: str | None = None  # following all-italic paragraph, if any
    nearest_heading: str | None = None


@dataclass(frozen=True)
class Heading:
    """One Markdown heading.

    ``level`` is 1 for ``#``, 2 for ``##``, and so on. ``line`` is the
    1-based line in the Markdown file. ``preceded_by_content`` is True
    when a non-heading block sits between the previous heading (or the
    start of the body) and this one.
    """

    level: int
    text: str
    line: int
    preceded_by_content: bool = False


@dataclass(frozen=True)
class TableBlock:
    """One Markdown table.

    ``index`` is 1-based in reading order. ``cells`` holds the rows, header
    first, each cell as its Markdown source text (inline formatting kept,
    escaped pipes unescaped). Every row has as many cells as the header:
    missing cells are empty and extra ones are dropped, as in GFM. ``line``
    is the 1-based line in the Markdown file where the table starts.
    ``nearest_heading`` is the text of the heading above it, if any.
    """

    index: int
    cells: tuple[tuple[str, ...], ...]
    line: int
    nearest_heading: str | None = None

    @property
    def columns(self) -> int:
        return len(self.cells[0]) if self.cells else 0

    @property
    def rows(self) -> int:
        """Row count, header row included."""
        return len(self.cells)


@dataclass(frozen=True)
class Document:
    title: str | None = None
    subtitle: str | None = None
    blocks: tuple[MermaidBlock, ...] = ()
    headings: tuple[Heading, ...] = ()
    tables: tuple[TableBlock, ...] = ()


@dataclass(frozen=True)
class RenderedImage:
    """A rendered diagram that can be rasterized at any scale.

    ``native_size`` is the pixel size at scale 1. ``rasterize(scale)`` returns
    PNG bytes drawn on ``background``. Vector renderers re-rasterize so the
    composer never has to upscale pixels.
    """

    native_size: tuple[int, int]
    background: str
    rasterize: Callable[[float], bytes] = field(repr=False, compare=False)


@dataclass(frozen=True)
class ImageRef:
    """One body image, ready for a marker, the manifest, and the HTML writer.

    ``order`` is 1-based in reading order. ``file`` is relative to the output
    folder, with forward slashes (``images/01.png``). ``marker`` is the
    visible placeholder, for example ``[Image 01: System overview]``.
    ``anchor_text`` is the paragraph immediately before the diagram, or
    ``None`` when there is not one. ``source_line`` is the 1-based line
    where the diagram source starts.
    """

    order: int
    file: str
    marker: str
    caption: str
    anchor_text: str | None
    source_line: int


@dataclass(frozen=True)
class Article:
    """The shaped article passed to ``ArticleWriter`` implementations.

    ``images`` lists the body images that were written, in reading order;
    writers take marker text from them. ``markdown`` is the article text and
    ``document`` its parse, for writers that render the body (HTML).
    ``heading_map`` is the ``--heading-map`` choice. A writer that needs none
    of these ignores them.
    """

    source: str = "article.md"
    images: tuple[ImageRef, ...] = ()
    cover: str | None = None
    markdown: str = ""
    document: Document | None = None
    heading_map: str = "auto"
