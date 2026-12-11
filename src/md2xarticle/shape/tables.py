"""Table placeholders: what the HTML writer emits instead of ``<table>``.

X's article editor has its own table tool, so each table becomes an
instruction line plus its contents as Markdown in one copyable block. The
human inserts the table in the editor and pastes the cells in.
"""

from __future__ import annotations

from md2xarticle.model import TableBlock

TIMES = "\u00d7"


def format_table_marker(table: TableBlock, total: int) -> str:
    """The instruction line: which table, and its size, columns first."""
    return (
        f"[Table {table.index} of {total}: insert a {table.columns}-column {TIMES} "
        f"{table.rows}-row table here (header row included), then paste the cells "
        "from the block below into it]"
    )


def _row(cells: tuple[str, ...]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def table_markdown(table: TableBlock) -> str:
    """The table as a Markdown pipe table, without alignment markers."""
    head, *body = table.cells
    divider = "| " + " | ".join("---" for _ in head) + " |"
    return "\n".join([_row(head), divider, *(_row(r) for r in body)])


def table_summary(table: TableBlock) -> str:
    """One checklist line for the run summary."""
    where = f"line {table.line}"
    if table.nearest_heading:
        where += f', under "{table.nearest_heading}"'
    return f"{table.columns} columns {TIMES} {table.rows} rows ({where})"
