"""Target (.fltar) and batch (.flbat) loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from flare_builder.batch_loader import find_batch_file, load_batch_target_names
from flare_builder.target_loader import find_target_file, load_target


def _write_fltar(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<CatapultTarget
  Type="WebHelp2"
  MasterToc="/Project/TOCs/Feature.fltoc"
  ConditionTagExpression="include[DocCond.feature] and exclude[CommonConditions_DoNotEdit.DoNotPublish]"
  MakeFileLowerCase="true"
  PatchHeadingLevels="false"
  OutputFile="FeatureGuide.html"
  MasterStylesheet="/Content/Resources/Stylesheets/Main.css">
  <Variables>
    <Variable Name="Guide/Name">Feature Guide</Variable>
  </Variables>
  <MetaTagList>
    <meta name="booktitle" content="[%=Guide.Name%]" />
  </MetaTagList>
</CatapultTarget>
""",
        encoding="utf-8",
    )
    return path


def test_find_and_load_target(tmp_path: Path) -> None:
    fltar = _write_fltar(tmp_path / "Project" / "Targets" / "FeatureGuide-HTML5.fltar")
    found = find_target_file(tmp_path, "Project/Targets/FeatureGuide-HTML5")
    assert found == fltar.resolve()
    cfg = load_target(tmp_path, "Project/Targets/FeatureGuide-HTML5.fltar")
    assert cfg.name == "FeatureGuide-HTML5"
    assert cfg.type == "WebHelp2"
    assert cfg.master_toc == "/Project/TOCs/Feature.fltoc"
    assert "DocCond.feature" in cfg.condition_expression
    assert cfg.make_file_lower_case is True
    assert cfg.patch_heading_levels is False
    assert cfg.variables["Guide.Name"] == "Feature Guide"
    assert cfg.metas["booktitle"] == "[%=Guide.Name%]"
    assert cfg.master_stylesheet == "/Content/Resources/Stylesheets/Main.css"


def test_find_target_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Target file not found"):
        find_target_file(tmp_path, "Project/Targets/Missing.fltar")


def test_load_batch_build_true_only(tmp_path: Path) -> None:
    targets = tmp_path / "Project" / "Targets"
    _write_fltar(targets / "A-HTML5.fltar")
    _write_fltar(targets / "B-HTML5.fltar")
    batch = targets / "All.flbat"
    batch.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<CatapultBatchTarget>
  <Targets>
    <Target Name="A-HTML5" Build="true" />
    <Target Name="B-HTML5" Build="false" />
  </Targets>
</CatapultBatchTarget>
""",
        encoding="utf-8",
    )
    assert find_batch_file(tmp_path, "All") == batch.resolve()
    names = load_batch_target_names(tmp_path, "All.flbat")
    assert names == ["Project/Targets/A-HTML5.fltar"]
