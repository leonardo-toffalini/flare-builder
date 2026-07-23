"""ConditionFilter parsing and allow rules (madbuild tag semantics)."""

from __future__ import annotations

from flare_builder.conditions import ConditionFilter, parse_conditions_attr


def test_from_expression_include_exclude_with_or() -> None:
    cond = ConditionFilter.from_expression(
        "include[DocCond.admin or General.ARS] and exclude[DocCond.install]"
    )
    assert cond.include == frozenset({"DocCond.admin", "General.ARS"})
    assert cond.exclude == frozenset({"DocCond.install"})


def test_from_expression_empty() -> None:
    cond = ConditionFilter.from_expression("")
    assert cond.include == frozenset()
    assert cond.exclude == frozenset()
    cond2 = ConditionFilter.from_expression("   ")
    assert cond2.include == frozenset()
    assert cond2.exclude == frozenset()


def test_allows_or_across_tags_exclude_wins_per_tag() -> None:
    cond = ConditionFilter(
        include=frozenset({"DocCond.admin"}),
        exclude=frozenset({"DocCond.install"}),
    )
    assert cond.allows(["DocCond.admin", "DocCond.install"]) is True
    assert cond.allows(["DocCond.install"]) is False
    assert cond.allows(["DocCond.admin"]) is True


def test_allows_untagged_always() -> None:
    cond = ConditionFilter(
        include=frozenset({"DocCond.admin"}),
        exclude=frozenset({"CommonConditions_DoNotEdit.DoNotPublish"}),
    )
    assert cond.allows([]) is True
    assert cond.allows(None) is True


def test_allows_exclude_only_empty_include() -> None:
    cond = ConditionFilter(
        include=frozenset(),
        exclude=frozenset({"CommonConditions_DoNotEdit.DoNotPublish"}),
    )
    assert cond.allows(["CommonConditions_DoNotEdit.DoNotPublish"]) is False
    assert cond.allows(["DocCond.feature"]) is True


def test_allows_include_set_rejects_unlisted() -> None:
    cond = ConditionFilter(
        include=frozenset({"DocCond.admin"}),
        exclude=frozenset(),
    )
    assert cond.allows(["DocCond.install"]) is False
    assert cond.allows(["DocCond.admin"]) is True


def test_parse_conditions_attr() -> None:
    assert parse_conditions_attr(None) == []
    assert parse_conditions_attr("") == []
    assert parse_conditions_attr("DocCond.admin, DocCond.install") == [
        "DocCond.admin",
        "DocCond.install",
    ]
