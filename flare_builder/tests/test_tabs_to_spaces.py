"""Whole-doc tab expansion must not rewrite raw ``<pre>`` content."""

from __future__ import annotations

from flare_builder.madbuild_body import _tabs_to_spaces


def test_tabs_to_spaces_preserves_tabs_inside_pre() -> None:
    """Madbuild keeps literal tabs in ordinary <pre>; do not expandtabs there."""
    raw = '<pre>\t"givenName": "Sam",</pre>'
    out = _tabs_to_spaces(raw)
    assert "\t" in out
    assert out == raw


def test_tabs_to_spaces_expands_tabs_outside_pre() -> None:
    raw = "\thello"
    out = _tabs_to_spaces(raw)
    assert "\t" not in out
    assert out == "    hello"
