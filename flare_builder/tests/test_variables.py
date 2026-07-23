"""VariableStore, Flare DateTime tokens, and bracket resolution."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flare_builder.variables import VariableStore, evaluate_datetime


def test_evaluate_datetime_flare_tokens() -> None:
    when = datetime(2024, 1, 2, 15, 4, 5)
    assert evaluate_datetime("dd MMMM yyyy, HH:mm", when) == "02 January 2024, 15:04"
    assert evaluate_datetime("yyyy-MM-dd", when) == "2024-01-02"
    assert evaluate_datetime("HH:mm:ss", when) == "15:04:05"


def test_evaluate_datetime_default_format() -> None:
    when = datetime(2024, 3, 4, 5, 6)
    assert evaluate_datetime("", when) == "04 March 2024, 05:06"
    assert evaluate_datetime("   ", when) == "04 March 2024, 05:06"


def test_apply_overrides_slash_to_dot() -> None:
    vs = VariableStore()
    vs.apply_overrides({"Guide/Name": "Feature"})
    assert vs.get("Guide.Name") == "Feature"
    assert vs.get("Guide/Name") == "Feature"


def test_resolve_text_nested_brackets() -> None:
    vs = VariableStore()
    vs.apply_overrides(
        {
            "A.Outer": "see [%=B.Inner%]",
            "B.Inner": "world",
        }
    )
    assert vs.resolve_text("hello [%=A.Outer%]") == "hello see world"


def test_resolve_text_repeated_same_var() -> None:
    vs = VariableStore()
    vs.apply_overrides({"Guide.Name": "X"})
    assert vs.resolve_text("[%=Guide.Name%] v[%=Guide.Name%]") == "X vX"


def test_load_project_sets_from_flvar(tmp_path: Path) -> None:
    var_dir = tmp_path / "Project" / "VariableSets"
    var_dir.mkdir(parents=True)
    (var_dir / "CommonVariables.flvar").write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<VariableSet>
  <Variable Name="Product">Active Roles</Variable>
  <Variable Name="BuildDate" Type="DateTime">dd MMMM yyyy</Variable>
</VariableSet>
""",
        encoding="utf-8",
    )
    vs = VariableStore()
    vs.load_project_sets(tmp_path)
    assert vs.get("CommonVariables.Product") == "Active Roles"
    # DateTime is evaluated at load time — just assert non-empty resolved date text.
    assert vs.get("CommonVariables.BuildDate")
    assert " " in vs.get("CommonVariables.BuildDate")
