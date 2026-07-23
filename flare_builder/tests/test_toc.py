"""TOC parse/flatten and Data/Tocs JS emission."""

from __future__ import annotations

from pathlib import Path

from flare_builder.conditions import ConditionFilter
from flare_builder.models import TocEntry
from flare_builder.paths import is_proxy_or_front_matter
from flare_builder.toc import flatten_topics, load_toc
from flare_builder.toc_data import write_flare_toc_js


def test_load_toc_and_flatten_conditions(tmp_path: Path) -> None:
    toc_path = tmp_path / "Project" / "TOCs" / "Guide.fltoc"
    toc_path.parent.mkdir(parents=True)
    toc_path.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<CatapultToc>
  <TocEntry Title="Root" Link="/Content/Guides/Guide/root.htm">
    <TocEntry Title="Install only" Link="/Content/Guides/Guide/install.htm"
              MadCap:conditions="DocCond.install"
              xmlns:MadCap="http://www.madcapsoftware.com/Schemas/MadCap.xsd" />
    <TocEntry Title="Always" Link="/Content/Guides/Guide/always.htm" />
  </TocEntry>
</CatapultToc>
""",
        encoding="utf-8",
    )
    entries = load_toc(tmp_path, "/Project/TOCs/Guide.fltoc")
    assert len(entries) == 1
    assert entries[0].title == "Root"
    assert len(entries[0].children) == 2

    cond = ConditionFilter(
        include=frozenset({"DocCond.admin"}),
        exclude=frozenset({"DocCond.install"}),
    )
    flat = flatten_topics(entries, cond)
    titles = [e.title for e in flat]
    assert "Root" in titles
    assert "Always" in titles
    assert "Install only" not in titles
    always = next(e for e in flat if e.title == "Always")
    assert always.depth == 1


def test_write_flare_toc_js_skips_proxy(tmp_path: Path) -> None:
    project = tmp_path
    topic = project / "Content" / "Guides" / "Guide" / "topic.htm"
    topic.parent.mkdir(parents=True)
    topic.write_text("<html/>", encoding="utf-8")
    proxy = project / "Content" / "Guides" / "Guide" / "ChromeProxy.htm"
    proxy.write_text("<html/>", encoding="utf-8")
    assert is_proxy_or_front_matter(str(proxy)) is True

    tree = [
        TocEntry(title="Ignored proxy", link="/Content/Guides/Guide/ChromeProxy.htm"),
        TocEntry(title="Real topic", link="/Content/Guides/Guide/topic.htm"),
    ]
    out = tmp_path / "Output"
    rel = write_flare_toc_js(
        output_dir=out,
        toc_name="Guide",
        toc_tree=tree,
        project_root=project,
        topic_web_paths={},
        make_lower=True,
    )
    assert rel == "Data/Tocs/Guide.js"
    main = (out / "Data" / "Tocs" / "Guide.js").read_text(encoding="utf-8")
    chunk = (out / "Data" / "Tocs" / "Guide_Chunk0.js").read_text(encoding="utf-8")
    assert main.startswith("define(")
    assert chunk.startswith("define(")
    assert "ChromeProxy" not in main and "ChromeProxy" not in chunk
    assert "topic.htm" in chunk
    assert "Real topic" in chunk
