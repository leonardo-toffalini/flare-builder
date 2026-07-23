"""Unit tests for comparison helpers (no ground-truth tree required)."""

from __future__ import annotations

from pathlib import Path

from flare_builder.tests.compare_utils import (
    discover_html5_targets,
    extract_visible_text,
    find_htm_content_mismatches,
    find_htm_markdown_mismatches,
    format_htm_markdown_unified_diff,
    htm_file_to_markdown,
    htm_path_diff,
    index_guides_htm,
    index_topics,
    normalize_htm_text,
    read_normalized_htm,
    score_topic,
    topic_coverage,
)


def test_index_and_score_roundtrip(tmp_path: Path) -> None:
    exact = tmp_path / "exact"
    home = tmp_path / "home"
    exact.mkdir()
    home.mkdir()
    (exact / "guides").mkdir()
    topic = (
        "<html><body><h1>Hello</h1><p>Active Roles version 8.3 does X.</p></body></html>"
    )
    (exact / "guides" / "hello.htm").write_text(topic, encoding="utf-8")
    (home / "hello.htm").write_text(
        "<html><body><nav>Contents</nav>"
        '<div id="mc-main-content"><h1>Hello</h1>'
        "<p>Active Roles version 9.0 does X.</p></div></body></html>",
        encoding="utf-8",
    )

    exact_topics = index_topics(exact, homemade=False)
    home_topics = index_topics(home, homemade=True)
    assert set(exact_topics) == {"hello.htm"}
    assert set(home_topics) == {"hello.htm"}

    coverage, missing = topic_coverage(exact_topics, home_topics)
    assert coverage == 1.0
    assert missing == []

    score = score_topic(exact_topics["hello.htm"], home_topics["hello.htm"])
    assert score.token_recall == 1.0
    assert score.sequence_ratio == 1.0


def test_extract_ignores_nav(tmp_path: Path) -> None:
    path = tmp_path / "t.htm"
    path.write_text(
        '<html><body><nav>SIDEBAR NOISE</nav>'
        '<div id="mc-main-content"><p>Only this</p></div></body></html>',
        encoding="utf-8",
    )
    text = extract_visible_text(path, homemade=True)
    assert "only this" in text
    assert "sidebar" not in text


def test_index_guides_htm_pairs_by_relpath(tmp_path: Path) -> None:
    root = tmp_path / "site"
    (root / "guides" / "a").mkdir(parents=True)
    (root / "guides" / "b").mkdir(parents=True)
    (root / "guides" / "a" / "same.htm").write_text("a", encoding="utf-8")
    (root / "guides" / "b" / "same.htm").write_text("b", encoding="utf-8")
    (root / "search.htm").write_text("skip", encoding="utf-8")

    indexed = index_guides_htm(root)
    assert set(indexed) == {
        "guides/a/same.htm",
        "guides/b/same.htm",
    }
    assert indexed["guides/a/same.htm"].read_text(encoding="utf-8") == "a"


def test_discover_html5_targets(tmp_path: Path) -> None:
    exact = tmp_path / "Output_exact"
    exact.mkdir()
    (exact / "FeatureGuide-HTML5").mkdir()
    (exact / "UpgradeGuide-HTML5").mkdir()
    (exact / "FeatureGuide-PDF").mkdir()
    (exact / "readme.txt").write_text("x", encoding="utf-8")
    assert discover_html5_targets(exact) == (
        "FeatureGuide-HTML5",
        "UpgradeGuide-HTML5",
    )
    assert discover_html5_targets(tmp_path / "missing") == ()


def test_htm_one_to_one_helpers(tmp_path: Path) -> None:
    exact = tmp_path / "exact"
    home = tmp_path / "home"
    (exact / "guides").mkdir(parents=True)
    (home / "guides").mkdir(parents=True)

    matching = "<html><body><p>Same</p></body></html>"
    (exact / "guides" / "ok.htm").write_text(matching.replace("\n", "\r\n"), encoding="utf-8")
    (home / "guides" / "ok.htm").write_text(matching, encoding="utf-8")

    (exact / "guides" / "diff.htm").write_text("<p>exact</p>\r\n", encoding="utf-8")
    (home / "guides" / "diff.htm").write_text("<p>home</p>\n", encoding="utf-8")

    (exact / "guides" / "only-exact.htm").write_text("x", encoding="utf-8")
    (home / "guides" / "only-home.htm").write_text("y", encoding="utf-8")

    exact_topics = index_guides_htm(exact)
    home_topics = index_guides_htm(home)

    only_exact, only_home = htm_path_diff(exact_topics, home_topics)
    assert only_exact == ["guides/only-exact.htm"]
    assert only_home == ["guides/only-home.htm"]

    assert normalize_htm_text("a\r\nb\rc") == "a\nb\nc"
    assert read_normalized_htm(exact_topics["guides/ok.htm"]) == matching
    assert read_normalized_htm(home_topics["guides/ok.htm"]) == matching

    # Cosmetic attr differences should not count as content mismatches
    (exact / "guides" / "xref.htm").write_text(
        '<a class="MCXref xref" xrefformat="{paratext}">Hello</a>\n',
        encoding="utf-8",
    )
    (home / "guides" / "xref.htm").write_text(
        '<a class="MCXref xref">Hello</a>\n',
        encoding="utf-8",
    )
    exact_topics = index_guides_htm(exact)
    home_topics = index_guides_htm(home)

    mismatches = find_htm_content_mismatches(exact_topics, home_topics)
    assert [m.relpath for m in mismatches] == ["guides/diff.htm"]


def test_htm_markdown_one_to_one_helpers(tmp_path: Path) -> None:
    exact = tmp_path / "exact"
    home = tmp_path / "home"
    (exact / "guides").mkdir(parents=True)
    (home / "guides").mkdir(parents=True)

    matching = (
        "<html><head><title>Same</title></head>"
        "<body><h1>Same</h1><p>Hello world.</p></body></html>"
    )
    (exact / "guides" / "ok.htm").write_text(
        matching.replace("\n", "\r\n"), encoding="utf-8"
    )
    (home / "guides" / "ok.htm").write_text(matching, encoding="utf-8")

    (exact / "guides" / "diff.htm").write_text(
        "<html><body><p>exact text</p></body></html>\r\n",
        encoding="utf-8",
    )
    (home / "guides" / "diff.htm").write_text(
        "<html><body><p>home text</p></body></html>\n",
        encoding="utf-8",
    )

    exact_topics = index_guides_htm(exact)
    home_topics = index_guides_htm(home)

    assert htm_file_to_markdown(exact_topics["guides/ok.htm"]) == htm_file_to_markdown(
        home_topics["guides/ok.htm"]
    )

    mismatches = find_htm_markdown_mismatches(exact_topics, home_topics)
    assert [m.relpath for m in mismatches] == ["guides/diff.htm"]

    diff = format_htm_markdown_unified_diff(
        exact_topics["guides/diff.htm"],
        home_topics["guides/diff.htm"],
    )
    assert "exact text" in diff
    assert "home text" in diff
