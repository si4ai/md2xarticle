"""Table placeholders: an instruction line plus the table as Markdown, and the --json checklist."""

from __future__ import annotations

import json

import pytest

from md2xarticle import cli
from md2xarticle.parse.markdown_it import MarkdownItParser
from md2xarticle.shape.tables import format_table_marker, table_markdown, table_summary
from md2xarticle.write.html import HTML, HtmlArticle, HtmlOptions, render_body, render_html

TIMES = "\u00d7"

SIMPLE = "| Name | Score |\n|------|------:|\n| A    | 1     |\n| B    | 2     |\n"


def parse(text: str):
    return MarkdownItParser().parse(text)


def body(text: str, **options) -> list[str]:
    return render_body(HtmlArticle(text, parse(text)), HtmlOptions(**options))


def marker(index: int, total: int, columns: int, rows: int) -> str:
    return (
        f"<p>[Table {index} of {total}: insert a {columns}-column {TIMES} {rows}-row table here "
        "(header row included), then paste the cells from the block below into it]</p>"
    )


# --- the placeholder -----------------------------------------------------------


def test_simple_table_is_an_instruction_and_one_markdown_block():
    assert body(SIMPLE) == [
        marker(1, 1, 2, 3),
        "<pre><code>| Name | Score |\n| --- | --- |\n| A | 1 |\n| B | 2 |</code></pre>",
    ]


def test_no_table_markup_is_written():
    html = render_html(HtmlArticle(SIMPLE, parse(SIMPLE)))
    for tag in ("<table", "<thead", "<tbody", "<tr", "<th", "<td"):
        assert tag not in html


def test_the_instruction_names_columns_before_rows():
    one = "| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |\n| 7 | 8 | 9 |\n"
    assert body(one)[0] == marker(1, 1, 3, 4)
    assert "3-column" in body(one)[0] and "4-row" in body(one)[0]


def test_header_only_table_counts_one_row():
    assert body("| a |\n|---|\n")[0] == marker(1, 1, 1, 1)


def test_alignment_markers_are_dropped():
    text = "| l | c | r |\n|:--|:-:|--:|\n| 1 | 2 | 3 |\n"
    assert body(text)[1] == "<pre><code>| l | c | r |\n| --- | --- | --- |\n| 1 | 2 | 3 |</code></pre>"


def test_inline_formatting_stays_as_markdown_text():
    text = "| a | b |\n|---|---|\n| **bold** and *it* | `code` [link](https://example.com/x) |\n"
    assert "| **bold** and *it* | `code` [link](https://example.com/x) |" in body(text)[1]


def test_escaped_pipes_stay_escaped_and_do_not_add_columns():
    text = "| a | b \\| c |\n|---|---|\n| `x\\|y` | z |\n"
    lines = body(text)
    assert lines[0] == marker(1, 1, 2, 2)
    assert lines[1] == "<pre><code>| a | b \\| c |\n| --- | --- |\n| `x\\|y` | z |</code></pre>"


def test_html_in_cells_is_escaped_in_the_block():
    assert "&lt;b&gt;" in body("| a |\n|---|\n| <b> |\n")[1]


def test_short_rows_are_padded_and_long_rows_trimmed_to_the_header():
    text = "| a | b |\n|---|---|\n| 1 |\n| 1 | 2 | 3 |\n"
    assert body(text)[1] == "<pre><code>| a | b |\n| --- | --- |\n| 1 |  |\n| 1 | 2 |</code></pre>"


def test_multiple_tables_are_numbered_in_reading_order():
    text = SIMPLE + "\nBetween.\n\n| x |\n|---|\n| 1 |\n\n> | q | r |\n> |---|---|\n"
    lines = body(text)
    markers = [ln for ln in lines if ln.startswith("<p>[Table")]
    assert markers == [marker(1, 3, 2, 3), marker(2, 3, 1, 2), marker(3, 3, 2, 1)]
    assert "<p>Between.</p>" in lines


def test_a_table_inside_a_quote_is_a_placeholder_too():
    lines = body("> | q | r |\n> |---|---|\n> | 1 | 2 |\n")
    assert lines[0] == "<blockquote>"
    assert lines[1] == marker(1, 1, 2, 2)
    assert lines[2].startswith("<pre><code>| q | r |")


def test_same_input_same_bytes():
    assert render_html(HtmlArticle(SIMPLE, parse(SIMPLE))) == render_html(HtmlArticle(SIMPLE, parse(SIMPLE)))


def test_the_html_option_keeps_a_real_table():
    lines = body("| a | b |\n|:--|--:|\n| 1 | **2** |\n", tables=HTML)
    assert lines == [
        "<table>", "<thead>", "<tr><th>a</th><th>b</th></tr>", "</thead>",
        "<tbody>", "<tr><td>1</td><td><strong>2</strong></td></tr>", "</tbody>", "</table>",
    ]


def test_options_reject_unknown_table_mode():
    with pytest.raises(ValueError, match="tables"):
        HtmlOptions(tables="grid")


def test_a_table_the_document_does_not_know_is_an_error():
    article = HtmlArticle(SIMPLE, parse("no tables here\n"))
    with pytest.raises(ValueError, match="tables do not match"):
        render_body(article)


# --- the parse -----------------------------------------------------------------


def test_a_table_is_not_the_anchor_of_a_diagram_after_it():
    text = "Intro line.\n\n" + SIMPLE + "\n```mermaid\nflowchart LR\n  A --> B\n```\n"
    assert parse(text).blocks[0].anchor_text is None


def test_front_matter_shifts_table_lines():
    text = "---\ntitle: T\n---\n\n" + SIMPLE
    assert parse(text).tables[0].line == 5


def test_summary_and_marker_helpers():
    table = parse(SIMPLE).tables[0]
    assert table_markdown(table).splitlines()[1] == "| --- | --- |"
    assert format_table_marker(table, 2).startswith("[Table 1 of 2: insert a 2-column ")
    assert table_summary(table) == f"2 columns {TIMES} 3 rows (line 1)"


# --- --json and the run summary ----------------------------------------------------


ARTICLE = (
    "# Title\n\n## Results\n\n" + SIMPLE + "\nText.\n\n## Later\n\n"
    "| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |\n"
)


def convert(tmp_path, capsys, *flags: str):
    path = tmp_path / "article.md"
    path.write_bytes(ARTICLE.encode("utf-8"))
    code = cli.main([str(path), "-o", str(tmp_path / "out"), *flags])
    out, _ = capsys.readouterr()
    return code, out


def test_json_lists_each_table_with_counts_and_place(tmp_path, capsys):
    code, out = convert(tmp_path, capsys, "--json")
    assert code == 0
    assert json.loads(out)["tables"] == [
        {"index": 1, "columns": 2, "rows": 3, "source_line": 5, "nearest_heading": "Results"},
        {"index": 2, "columns": 3, "rows": 3, "source_line": 14, "nearest_heading": "Later"},
    ]


def test_json_tables_is_empty_without_tables(tmp_path, capsys):
    path = tmp_path / "plain.md"
    path.write_bytes(b"# T\n\nText.\n")
    assert cli.main([str(path), "-o", str(tmp_path / "out"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["tables"] == []


def test_text_summary_is_a_checklist(tmp_path, capsys):
    code, out = convert(tmp_path, capsys)
    assert code == 0
    assert "Tables (insert each in the X editor, then paste its cells)" in out
    assert f'  01  2 columns {TIMES} 3 rows (line 5, under "Results")' in out
    assert f'  02  3 columns {TIMES} 3 rows (line 14, under "Later")' in out
    assert "[Table N of M]" in out


def test_article_html_has_the_placeholders(tmp_path, capsys):
    convert(tmp_path, capsys, "--json")
    html = (tmp_path / "out" / "article.html").read_text(encoding="utf-8")
    assert "[Table 1 of 2: insert a 2-column" in html and "[Table 2 of 2: insert a 3-column" in html
    assert "<table" not in html
