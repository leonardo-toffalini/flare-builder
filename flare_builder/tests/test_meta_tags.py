"""Meta tag set load and merge (empty values dropped)."""

from __future__ import annotations

from pathlib import Path

from flare_builder.meta_tags import DEFAULT_META_SET, load_meta_set, merge_metas
from flare_builder.variables import VariableStore


def test_load_and_merge_metas(tmp_path: Path) -> None:
    meta_path = tmp_path / DEFAULT_META_SET
    meta_path.parent.mkdir(parents=True)
    meta_path.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<metaSet>
  <meta name="author" content="Docs Team" />
  <meta name="booktitle" content="Default Title" />
  <meta name="empty-default" content="" />
</metaSet>
""",
        encoding="utf-8",
    )
    loaded = load_meta_set(tmp_path)
    assert loaded["author"] == "Docs Team"
    assert loaded["booktitle"] == "Default Title"

    vs = VariableStore()
    vs.apply_overrides({"Guide.Name": "Feature Guide"})
    merged = merge_metas(
        tmp_path,
        {
            "booktitle": "[%=Guide.Name%]",
            "empty": "",
            "keywords": "  ",
        },
        vs,
    )
    assert merged["author"] == "Docs Team"
    assert merged["booktitle"] == "Feature Guide"
    assert "empty" not in merged
    assert "keywords" not in merged
    assert "empty-default" not in merged


def test_load_meta_set_missing(tmp_path: Path) -> None:
    assert load_meta_set(tmp_path) == {}
