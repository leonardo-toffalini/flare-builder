"""MadCap:conditionalText build-time filtering (HTML5 parity)."""

from __future__ import annotations

from flare_builder.conditions import ConditionFilter
from flare_builder.madbuild_body import (
    _expand_conditional_text,
    _remove_excluded_elements,
)

_PAIR = (
    '<MadCap:conditionalText MadCap:conditions="DocCond.admin">'
    "<i class=\"Guide\">Admin wording</i>"
    "</MadCap:conditionalText>"
    '<MadCap:conditionalText MadCap:conditions="DocCond.install">'
    "<a href=\"install.htm\">Install wording</a>"
    "</MadCap:conditionalText>"
)


def test_drops_excluded_sibling_keeps_included() -> None:
    """Admin target: keep DocCond.admin, drop DocCond.install."""
    cond = ConditionFilter(
        include=frozenset({"DocCond.admin", "General.ARS"}),
        exclude=frozenset({"DocCond.install"}),
    )
    out = _expand_conditional_text(f"<p>see {_PAIR}.</p>", cond)
    assert 'data-mc-conditions="DocCond.admin"' in out
    assert "Admin wording" in out
    assert "DocCond.install" not in out
    assert "Install wording" not in out


def test_install_target_keeps_install_drops_admin() -> None:
    cond = ConditionFilter(
        include=frozenset({"DocCond.install", "General.ARS"}),
        exclude=frozenset({"DocCond.admin"}),
    )
    out = _expand_conditional_text(f"<p>see {_PAIR}.</p>", cond)
    assert 'data-mc-conditions="DocCond.install"' in out
    assert "Install wording" in out
    assert "DocCond.admin" not in out
    assert "Admin wording" not in out


def test_keeps_unselected_but_not_excluded_for_runtime() -> None:
    """Upgrade-style: DocCond.upgrade is neither included nor excluded."""
    cond = ConditionFilter(
        include=frozenset({"General.ARS", "CommonConditions_DoNotEdit.HTML5"}),
        exclude=frozenset({"DocCond.releasenotes"}),
    )
    raw = (
        '<MadCap:conditionalText MadCap:conditions="DocCond.upgrade">'
        "upgrade branch"
        "</MadCap:conditionalText>"
        '<MadCap:conditionalText MadCap:conditions="DocCond.releasenotes">'
        "rn branch"
        "</MadCap:conditionalText>"
    )
    out = _expand_conditional_text(raw, cond)
    assert 'data-mc-conditions="DocCond.upgrade"' in out
    assert "upgrade branch" in out
    assert "DocCond.releasenotes" not in out
    assert "rn branch" not in out


def test_drops_product_channel_excluded_sibling() -> None:
    """ARS vs ARSSyncService paired branches."""
    cond = ConditionFilter(
        include=frozenset({"General.ARS"}),
        exclude=frozenset({"General.ARSSyncService"}),
    )
    raw = (
        '<MadCap:conditionalText MadCap:conditions="General.ARS">ARS</MadCap:conditionalText>'
        '<MadCap:conditionalText MadCap:conditions="General.ARSSyncService">'
        "Sync</MadCap:conditionalText>"
    )
    out = _expand_conditional_text(raw, cond)
    assert 'data-mc-conditions="General.ARS"' in out
    assert "ARS" in out
    assert "ARSSyncService" not in out
    assert "Sync" not in out


def test_dropping_mid_sentence_peer_keeps_preceding_space() -> None:
    """Excluded xref peer must not eat the space after prose like 'see '."""
    cond = ConditionFilter(
        include=frozenset({"DocCond.WI-config", "General.ARS"}),
        exclude=frozenset({"DocCond.install"}),
    )
    raw = (
        "<p>see "
        '<MadCap:xref MadCap:conditions="DocCond.install">A</MadCap:xref>'
        '<MadCap:conditionalText MadCap:conditions="DocCond.WI-config">B'
        "</MadCap:conditionalText>.</p>"
    )
    out = _expand_conditional_text(_remove_excluded_elements(raw, cond), cond)
    assert "see <MadCap:conditionalText" in out
    assert 'data-mc-conditions="DocCond.WI-config"' in out
    assert out.count("B") == 1
    assert "DocCond.install" not in out
    assert ">A<" not in out


def test_dropping_mid_sentence_anchor_peer_keeps_preceding_space() -> None:
    """Paired conditioned <a> peers (ARS vs ARSSyncService) keep 'see '."""
    cond = ConditionFilter(
        include=frozenset({"General.ARSSyncService"}),
        exclude=frozenset({"General.ARS"}),
    )
    raw = (
        "<p>see "
        '<a href="ars.htm" MadCap:conditions="General.ARS">ARS link</a>'
        '<a href="sync.htm" MadCap:conditions="General.ARSSyncService">'
        "Sync link</a>.</p>"
    )
    out = _remove_excluded_elements(raw, cond)
    assert "see <a href=\"sync.htm\"" in out
    assert "Sync link" in out
    assert "ARS link" not in out
    assert "General.ARS\"" not in out


def test_dropping_line_only_element_removes_indent_line() -> None:
    """Exclusive block alone on its line still drops leading indent + newline."""
    cond = ConditionFilter(
        include=frozenset({"General.ARS"}),
        exclude=frozenset({"DocCond.install"}),
    )
    raw = (
        "<p>before</p>\n"
        '    <p MadCap:conditions="DocCond.install">gone</p>\n'
        "<p>after</p>"
    )
    out = _remove_excluded_elements(raw, cond)
    assert "gone" not in out
    assert out == "<p>before</p>\n<p>after</p>"
