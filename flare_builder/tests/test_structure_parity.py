"""Structural parity checks vs madbuild Output_exact."""

from __future__ import annotations

from pathlib import Path

import pytest

REQUIRED_HTML_DIRS = ("guides", "resources", "Skins", "Data")
REQUIRED_HTML_FILES = (
    "search.htm",
    "Data/HelpSystem.xml",
    "Data/Tocs",
    "resources/Scripts/MadCapAll.js",
    "Skins/Default/Stylesheets/Topic.css",
)


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", ("FeatureGuide-HTML5", "UpgradeGuide-HTML5"))
def test_html_output_layout_matches_madbuild_shape(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    home = homemade_root / target_name
    exact = ground_truth_root / target_name
    assert home.is_dir()
    assert exact.is_dir()

    for name in REQUIRED_HTML_DIRS:
        assert (home / name).is_dir(), f"missing dir {name}"
        assert (exact / name).is_dir()

    assert (home / "resources" / "Scripts" / "MadCapAll.js").is_file()
    assert (home / "Skins" / "Default" / "Stylesheets" / "Topic.css").is_file()
    assert (home / "search.htm").is_file()
    assert (home / "Data" / "HelpSystem.xml").is_file()
    assert any((home / "Data" / "Tocs").glob("*.js")), "missing TOC js"

    # Topics live under guides/ like madbuild
    home_topics = list((home / "guides").rglob("*.htm"))
    exact_topics = list((exact / "guides").rglob("*.htm"))
    assert home_topics, "no guides/*.htm topics"
    assert len(home_topics) >= 0.9 * len(exact_topics) or len(home_topics) >= 20

    sample = home_topics[0]
    text = sample.read_text(encoding="utf-8", errors="ignore")
    assert 'id="mc-main-content"' in text
    assert "Skins/Default/Stylesheets/Topic.css" in text
    assert "MadCapAll.js" in text
    assert "data-mc-help-system-file-name" in text
