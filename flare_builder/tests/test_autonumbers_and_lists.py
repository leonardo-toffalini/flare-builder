"""Figure/Table autonumbers and MadCap:continue ordered lists."""

from __future__ import annotations

from flare_builder.madbuild_body import _apply_autonumbers, _number_ordered_lists


def test_apply_autonumbers_figures_and_tables_share_series() -> None:
    counters: dict[str, int] = {}
    text = (
        '<p MadCap:autonum="Figure 1: ">First</p>'
        '<p MadCap:autonum="Figure 1: ">Second</p>'
        "<caption>Bare caption</caption>"
    )
    out = _apply_autonumbers(text, counters)
    assert 'data-mc-autonum="Figure 1: "' in out
    assert 'data-mc-autonum="Figure 2: "' in out
    assert '<span class="autonumber"><span>Figure 1: </span></span>' in out
    assert '<span class="autonumber"><span>Figure 2: </span></span>' in out
    assert 'data-mc-autonum="Table 1: "' in out
    assert counters["Figure"] == 2
    assert counters["Table"] == 1


def test_apply_autonumbers_appendix_keeps_transparent() -> None:
    counters: dict[str, int] = {}
    text = '<p MadCap:autonum="Appendix A: ">App</p>'
    out = _apply_autonumbers(text, counters)
    assert 'data-mc-autonum="Appendix A: "' in out
    assert 'class="Transparent"' in out
    assert "Figure" not in counters


def test_number_ordered_lists_continue() -> None:
    text = (
        "<ol><li>One</li><li>Two</li></ol>"
        '<ol MadCap:continue="true"><li>Three</li></ol>'
    )
    out = _number_ordered_lists(text)
    assert '<li value="1">' in out
    assert '<li value="2">' in out
    assert 'data-mc-continue="true"' in out
    assert "MadCap:continue" not in out
    assert '<li value="3">' in out


def test_number_ordered_lists_nested_ul_li_unnumbered() -> None:
    text = "<ol><li>A<ul><li>nested</li></ul></li><li>B</li></ol>"
    out = _number_ordered_lists(text)
    assert '<li value="1">' in out
    assert '<li value="2">' in out
    # Nested ul's li must not get a value=
    assert "<ul><li>nested</li></ul>" in out or "<ul><li>nested</li>" in out
    assert out.count('value="') == 2
