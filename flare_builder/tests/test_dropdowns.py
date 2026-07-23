"""MadCap:dropDown → MCDropDown markup."""

from __future__ import annotations

from flare_builder.madbuild_body import _expand_dropdowns


def test_expand_dropdowns_emits_mcdropdown() -> None:
    raw = (
        "<MadCap:dropDown>"
        "<MadCap:dropDownHead>"
        "<MadCap:dropDownHotspot>Details</MadCap:dropDownHotspot>"
        "</MadCap:dropDownHead>"
        "<MadCap:dropDownBody><p>Hidden body</p></MadCap:dropDownBody>"
        "</MadCap:dropDown>"
    )
    out = _expand_dropdowns(raw)
    assert "MadCap:dropDown" not in out
    assert 'class="MCDropDown MCDropDown_Closed dropDown"' in out
    assert "MCDropDownHotSpot" in out
    assert "Details" in out
    assert 'class="MCDropDownBody dropDownBody"' in out
    assert "<p>Hidden body</p>" in out
    assert "Skins/Default/Stylesheets/Images/transparent.gif" in out
