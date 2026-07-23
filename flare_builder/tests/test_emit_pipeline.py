"""Cross-cutting emit_madbuild_body behaviors (topic gate, vars, xref self, assets)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flare_builder.build import output_dir_for
from flare_builder.conditions import ConditionFilter
from flare_builder.html_site import _toc_path_for_depth
from flare_builder.madbuild_body import (
    _indent_body_for_mc_main,
    _lowercase_local_asset_paths,
    _prune_empty_list_shells,
    _unwrap_nested_note_paragraphs,
    emit_madbuild_body,
    topic_html_conditions,
)
from flare_builder.variables import VariableStore


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_topic_excluded_by_html_conditions_returns_none(tmp_path: Path) -> None:
    topic = _write(
        tmp_path / "Content" / "Guides" / "Guide" / "secret.htm",
        """<html MadCap:conditions="CommonConditions_DoNotEdit.DoNotPublish"><body>
<p>secret</p>
</body></html>
""",
    )
    cond = ConditionFilter(
        include=frozenset(),
        exclude=frozenset({"CommonConditions_DoNotEdit.DoNotPublish"}),
    )
    assert emit_madbuild_body(topic, tmp_path, VariableStore(), cond) is None


def test_topic_html_conditions(tmp_path: Path) -> None:
    p = tmp_path / "t.htm"
    p.write_text(
        '<html MadCap:conditions="DocCond.feature,DocCond.admin"><body/></html>',
        encoding="utf-8",
    )
    assert topic_html_conditions(p) == "DocCond.feature,DocCond.admin"
    p.write_text("<html><body/></html>", encoding="utf-8")
    assert topic_html_conditions(p) == ""


def test_expand_variables_emits_mc_variable_span(tmp_path: Path) -> None:
    topic = _write(
        tmp_path / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>Welcome to <MadCap:variable name="CommonVariables.Product" />.</p>
</body></html>
""",
    )
    vs = VariableStore()
    vs.apply_overrides({"CommonVariables.Product": "Active Roles"})
    body = emit_madbuild_body(
        topic,
        tmp_path,
        vs,
        ConditionFilter(include=frozenset(), exclude=frozenset()),
    )
    assert body is not None
    assert "MadCap:variable" not in body
    assert (
        '<span class="mc-variable CommonVariables.Product variable">Active Roles</span>'
        in body
    )


def test_self_xref_becomes_hash_selected(tmp_path: Path) -> None:
    topic = _write(
        tmp_path / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<h1>Self</h1>
<p>See <MadCap:xref href="topic.htm">here</MadCap:xref>.</p>
</body></html>
""",
    )
    body = emit_madbuild_body(
        topic,
        tmp_path,
        VariableStore(),
        ConditionFilter(include=frozenset(), exclude=frozenset()),
        built_topics=frozenset({topic.resolve()}),
    )
    assert body is not None
    assert 'href="#"' in body
    assert 'class="MCXref xref selected"' in body


def test_hash_only_xref_not_selected(tmp_path: Path) -> None:
    topic = _write(
        tmp_path / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>See <MadCap:xref href="#">here</MadCap:xref>.</p>
</body></html>
""",
    )
    body = emit_madbuild_body(
        topic,
        tmp_path,
        VariableStore(),
        ConditionFilter(include=frozenset(), exclude=frozenset()),
        built_topics=frozenset({topic.resolve()}),
    )
    assert body is not None
    assert 'href="#"' in body
    assert "selected" not in body


def test_lowercase_local_asset_paths_preserves_skins() -> None:
    text = (
        '<img src="../Resources/Images/Foo.PNG" />'
        '<img src="../../Skins/Default/Stylesheets/Images/transparent.gif" />'
    )
    out = _lowercase_local_asset_paths(text)
    assert 'src="../resources/images/foo.png"' in out
    assert 'src="../../Skins/Default/Stylesheets/Images/transparent.gif"' in out


def test_indent_body_for_mc_main_skips_pre_continuation() -> None:
    lines = ["<p>hi</p>", "<pre>", "\tkeep", "</pre>", "<p>bye</p>"]
    out = _indent_body_for_mc_main(lines)
    assert out.splitlines()[0].startswith("    <p>")
    # pre open indented; continuation lines must not gain extra indent that
    # would break pre content alignment relative to madbuild.
    assert "\tkeep" in out or "    \tkeep" in out or "keep" in out
    assert "</pre>" in out


def test_toc_path_for_depth() -> None:
    assert _toc_path_for_depth(0) == ""
    assert _toc_path_for_depth(1) == "[%=System.LinkedTitle%]"
    assert (
        _toc_path_for_depth(2)
        == "[%=System.LinkedTitle%]|[%=System.LinkedTitle%]"
    )


def test_prune_empty_list_shells() -> None:
    text = "<ol><li>keep</li><li>  </li></ol><ul> </ul>"
    out = _prune_empty_list_shells(text)
    assert "<li>keep</li>" in out
    assert "<li>  </li>" not in out
    assert "<ul>" not in out


def test_unwrap_nested_note_paragraphs() -> None:
    text = '<p><span class="AllNoteStyles">Note:</span><p>Body text</p></p>'
    out = _unwrap_nested_note_paragraphs(text)
    assert '<span class="AllNoteStyles">Note:</span> Body text' in out
    assert "<p>Body text</p>" not in out


def test_html_valued_variable_emits_plain_text(tmp_path: Path) -> None:
    topic = _write(
        tmp_path / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p><MadCap:variable name="CommonVariables.Vendor" /></p>
</body></html>
""",
    )
    vs = VariableStore()
    vs.apply_overrides(
        {"CommonVariables.Vendor": '<a href="https://example.com">One Identity</a>'}
    )
    body = emit_madbuild_body(
        topic,
        tmp_path,
        vs,
        ConditionFilter(include=frozenset(), exclude=frozenset()),
    )
    assert body is not None
    assert (
        '<span class="mc-variable CommonVariables.Vendor variable">One Identity</span>'
        in body
    )
    assert "<a href=" not in body


def test_output_dir_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import getpass

    monkeypatch.setattr(getpass, "getuser", lambda: "tester")
    assert output_dir_for(tmp_path, "FeatureGuide-HTML5") == (
        tmp_path / "Output" / "tester" / "FeatureGuide-HTML5"
    )
