"""``<title>`` derived from emitted body ``<h1>`` (HTML5 parity)."""

from __future__ import annotations

from flare_builder.html_site import _title_from_body_h1


def test_title_from_h1_strips_indent_after_variable_span() -> None:
    """Newline/indent before </h1> must not become a trailing space in <title>."""
    body = (
        '<h1><span class="mc-variable">Active Directory</span>\n'
        "            </h1>"
    )
    assert _title_from_body_h1(body) == "Active Directory"


def test_title_from_h1_keeps_same_line_trailing_space() -> None:
    """Madbuild keeps a trailing space that sits in the heading text itself."""
    body = "<h1>Modifying an IBM RACF connection </h1>"
    assert _title_from_body_h1(body) == "Modifying an IBM RACF connection "


def test_title_from_h1_keeps_trailing_space_after_variable() -> None:
    body = (
        "<h1>Viewing status for "
        '<span class="mc-variable">Entra</span> tenants and applications </h1>'
    )
    assert (
        _title_from_body_h1(body)
        == "Viewing status for Entra tenants and applications "
    )
