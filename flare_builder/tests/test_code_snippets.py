"""Unit tests for MadCap codeSnippet → madbuild HTML emission."""

from __future__ import annotations

from flare_builder.conditions import ConditionFilter
from flare_builder.madbuild_body import (
    _collapse_conditional_comma_whitespace,
    _expand_code_snippets,
    _expand_conditional_text,
    _format_code_snippet_body,
)


def test_format_code_snippet_converts_padding_and_trailing_spaces_to_nbsp() -> None:
    body = (
        "[ServerName]                    = @@SERVERNAME\n"
        ", hyperthread_ratio \n"
        "    , [PhysicalCPU]"
    )
    out = _format_code_snippet_body(body, "")
    assert out.startswith("<code>")
    assert "[ServerName]" + ("&#160;" * 20) + "= @@SERVERNAME<br />" in out
    assert ", hyperthread_ratio&#160;<br />" in out
    assert ("&#160;" * 4) + ", [PhysicalCPU]" in out
    # Single inter-token spaces stay regular spaces.
    assert "= @@" in out
    assert ", hyperthread" in out


def test_format_code_snippet_preserves_line_breaks_as_br() -> None:
    body = "select\n[LogicalCPUs]\n, hyperthread_ratio"
    out = _format_code_snippet_body(body, "")
    assert out == (
        "<code>select<br />[LogicalCPUs]<br />, hyperthread_ratio</code>"
    )


def test_format_code_snippet_expands_all_leading_tabs_to_nbsp() -> None:
    """Multi-tab indent must become a full nbsp run (madbuild tab width 4)."""
    body = '<?xml version="1.0"?>\n\t\t\t\t\t<soap:Body>'
    out = _format_code_snippet_body(body, "XML")
    # 5 tabs × 4 spaces → 20 &#160; before the tag (highlight spans ignored).
    assert ("&#160;" * 20) + '<span style="color: #63a35c; ">&lt;soap:Body&gt;</span>' in out
    assert "\t" not in out


def test_conditional_comma_collapse_skips_code_snippet_body() -> None:
    sql = (
        "<MadCap:codeSnippetBody xml:space=\"preserve\">"
        "select\n"
        "     [LogicalCPUs]\n"
        "    , hyperthread_ratio\n"
        "</MadCap:codeSnippetBody>"
    )
    prose = "keep me\n    , and join this comma"
    text = f"<p>{prose}</p>{sql}"
    out = _collapse_conditional_comma_whitespace(text)
    assert "keep me, and join this comma" in out
    assert "\n    , hyperthread_ratio" in out


def test_expand_conditional_text_does_not_jam_sql_leading_commas() -> None:
    raw = """<html><body>
            <MadCap:codeSnippet>
                <MadCap:codeSnippetBody xml:space="preserve">select
     [LogicalCPUs]
    , hyperthread_ratio
    , [PhysicalCPU]
</MadCap:codeSnippetBody>
            </MadCap:codeSnippet>
        </body></html>"""
    cond = ConditionFilter(include=set(), exclude=set())
    after_cond = _expand_conditional_text(raw, cond)
    assert "\n    , hyperthread_ratio" in after_cond
    expanded = _expand_code_snippets(after_cond)
    assert "[LogicalCPUs]<br />" in expanded or "[LogicalCPUs]&#160;" in expanded
    assert ", hyperthread_ratio" in expanded
    assert "[LogicalCPUs], hyperthread_ratio" not in expanded


def test_expand_code_snippets_emits_line_number_gutter_when_enabled() -> None:
    """Madbuild puts a codeSnippetLineNumbers span before <code> when useLineNumbers."""
    raw = (
        "<MadCap:codeSnippet>"
        '<MadCap:codeSnippetBody MadCap:useLineNumbers="True" '
        'MadCap:lineNumberStart="1" MadCap:continue="False" '
        'xml:space="preserve" style="mc-code-lang: XML;">'
        "&lt;DynamicGroupXML\n"
        '  Attr="x"\n'
        "  Attr2=\"y\"\n"
        "  Attr3=\"z\"\n"
        "/&gt;\n"
        "</MadCap:codeSnippetBody>"
        "</MadCap:codeSnippet>"
    )
    out = _expand_code_snippets(raw)
    assert 'data-mc-use-line-numbers="True"' in out
    expected_gutter = (
        '<span class="codeSnippetLineNumbers" '
        'style="border-right: #AAA 2px solid;" aria-hidden="true">'
        "1\n2\n3\n4\n5\n"
        "</span>"
    )
    assert expected_gutter in out
    assert f"<pre>{expected_gutter}<code>" in out


def test_expand_code_snippets_skips_line_number_gutter_when_disabled() -> None:
    raw = (
        "<MadCap:codeSnippet>"
        '<MadCap:codeSnippetBody MadCap:useLineNumbers="False" '
        'xml:space="preserve">line1\nline2\n</MadCap:codeSnippetBody>'
        "</MadCap:codeSnippet>"
    )
    out = _expand_code_snippets(raw)
    assert "codeSnippetLineNumbers" not in out
    assert "<pre><code>" in out
