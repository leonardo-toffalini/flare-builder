"""Out-of-target MadCap:xref degrades to a colored span (no <a>)."""

from __future__ import annotations

from pathlib import Path

from flare_builder.conditions import ConditionFilter
from flare_builder.madbuild_body import emit_madbuild_body
from flare_builder.variables import VariableStore


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_out_of_target_xref_becomes_colored_span(tmp_path: Path) -> None:
    project = tmp_path
    topic = _write(
        project / "Content" / "Guides" / "Install" / "topic.htm",
        """<html><body>
<p>See <MadCap:xref href="../Other/elsewhere.htm"><span style="color: #0a96d1;" class="mcFormatColor">Elsewhere title</span></MadCap:xref>.</p>
</body></html>
""",
    )
    elsewhere = _write(
        project / "Content" / "Guides" / "Other" / "elsewhere.htm",
        """<html><body><h1>Elsewhere title</h1></body></html>
""",
    )
    variables = VariableStore()
    cond = ConditionFilter(include=frozenset(), exclude=frozenset())

    body = emit_madbuild_body(
        topic,
        project,
        variables,
        cond,
        built_topics=frozenset({topic.resolve()}),
    )
    assert body is not None
    assert "MCXref" not in body
    assert "<a " not in body
    assert (
        '<span style="color: #0a96d1;" class="mcFormatColor">Elsewhere title</span>'
        in body
    )
    # Target exists on disk; membership in built_topics is what matters.
    assert elsewhere.is_file()


def test_in_target_xref_keeps_anchor(tmp_path: Path) -> None:
    project = tmp_path
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>See <MadCap:xref href="elsewhere.htm"><span style="color: #0a96d1;" class="mcFormatColor">Elsewhere title</span></MadCap:xref>.</p>
</body></html>
""",
    )
    elsewhere = _write(
        project / "Content" / "Guides" / "Guide" / "elsewhere.htm",
        """<html><body><h1>Elsewhere title</h1></body></html>
""",
    )
    variables = VariableStore()
    cond = ConditionFilter(include=frozenset(), exclude=frozenset())

    body = emit_madbuild_body(
        topic,
        project,
        variables,
        cond,
        built_topics=frozenset({topic.resolve(), elsewhere.resolve()}),
    )
    assert body is not None
    assert 'class="MCXref xref"' in body
    assert 'href="elsewhere.htm"' in body
    assert (
        '<span style="color: #016b91;" class="mcFormatColor">Elsewhere title</span>'
        in body
    )


def test_xref_paratext_keeps_same_line_trailing_space(tmp_path: Path) -> None:
    """Madbuild {paratext} keeps a trailing space that sits in the target h1."""
    project = tmp_path
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>See <MadCap:xref href="health.htm">health</MadCap:xref>.</p>
</body></html>
""",
    )
    health = _write(
        project / "Content" / "Guides" / "Guide" / "health.htm",
        """<html><body>
<h1>Viewing status for applications </h1>
</body></html>
""",
    )
    variables = VariableStore()
    cond = ConditionFilter(include=frozenset(), exclude=frozenset())

    body = emit_madbuild_body(
        topic,
        project,
        variables,
        cond,
        built_topics=frozenset({topic.resolve(), health.resolve()}),
    )
    assert body is not None
    assert (
        '<span style="color: #016b91;" class="mcFormatColor">'
        "Viewing status for applications </span>"
    ) in body


def test_xref_paratext_drops_indent_before_closing_h1(tmp_path: Path) -> None:
    """Newline/indent before </h1> must not become a trailing space in {paratext}."""
    project = tmp_path
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>See <MadCap:xref href="ad.htm">ad</MadCap:xref>.</p>
</body></html>
""",
    )
    ad = _write(
        project / "Content" / "Guides" / "Guide" / "ad.htm",
        '<html><body><h1>Active Directory\n            </h1></body></html>\n',
    )
    variables = VariableStore()
    cond = ConditionFilter(include=frozenset(), exclude=frozenset())

    body = emit_madbuild_body(
        topic,
        project,
        variables,
        cond,
        built_topics=frozenset({topic.resolve(), ad.resolve()}),
    )
    assert body is not None
    assert (
        '<span style="color: #016b91;" class="mcFormatColor">Active Directory</span>'
        in body
    )
    assert "Active Directory </span>" not in body


def test_xref_paratext_keeps_bookmark_caption_leading_whitespace(
    tmp_path: Path,
) -> None:
    """Madbuild keeps leading newline from caption text after <a name> in {paratext}.

    Tabs may be expanded to spaces by the body pipeline; the newline is what
    creates the Markdown soft break that must match madbuild.
    """
    project = tmp_path
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>see <MadCap:xref href="ops.htm#core-ops">ops</MadCap:xref>.</p>
</body></html>
""",
    )
    ops = _write(
        project / "Content" / "Guides" / "Guide" / "ops.htm",
        "<html><body><table><caption>"
        '<a name="core-ops"></a>\n\t\t\t\tCore operations supported by SPML Provider'
        "</caption></table></body></html>\n",
    )
    variables = VariableStore()
    cond = ConditionFilter(include=frozenset(), exclude=frozenset())

    body = emit_madbuild_body(
        topic,
        project,
        variables,
        cond,
        built_topics=frozenset({topic.resolve(), ops.resolve()}),
    )
    assert body is not None
    assert 'class="mcFormatColor">\n' in body
    assert "Core operations supported by SPML Provider</span>" in body
    assert 'class="mcFormatColor">Core operations' not in body
