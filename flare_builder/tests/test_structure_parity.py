"""Structural parity checks vs madbuild Output_exact."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from flare_builder.tests.compare_utils import discover_html5_targets

REQUIRED_HTML_DIRS = ("guides", "resources", "Skins", "Data")
REQUIRED_HTML_FILES = (
    "search.htm",
    "Data/HelpSystem.xml",
    "Data/Tocs",
    "resources/Scripts/MadCapAll.js",
    "Skins/Default/Stylesheets/Topic.css",
)


def _define_payload(js_text: str) -> object:
    m = re.match(r"define\((.*)\);\s*\Z", js_text.strip(), re.DOTALL)
    assert m, f"expected define(...); got {js_text[:80]!r}"
    return json.loads(m.group(1))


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


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", ("FeatureGuide-HTML5", "UpgradeGuide-HTML5"))
def test_toc_js_shape_matches_madbuild(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    """Data/Tocs/*.js must be valid define() JSON with no Proxy stems."""
    home = homemade_root / target_name
    exact = ground_truth_root / target_name
    home_tocs = sorted((home / "Data" / "Tocs").glob("*.js"))
    exact_tocs = sorted((exact / "Data" / "Tocs").glob("*.js"))
    assert home_tocs, "missing homemade TOC js"
    assert {p.name for p in home_tocs} == {p.name for p in exact_tocs}

    for path in home_tocs:
        if path.name.endswith("_Chunk0.js"):
            payload = _define_payload(path.read_text(encoding="utf-8"))
            assert isinstance(payload, dict)
            for href in payload:
                stem = Path(str(href)).stem.lower()
                assert not re.search(r"proxy(_donotedit)?$", stem)
        else:
            meta = _define_payload(path.read_text(encoding="utf-8"))
            assert isinstance(meta, dict)
            assert meta.get("numchunks") == 1
            assert "tree" in meta
            assert "chunkstart" in meta


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", ("FeatureGuide-HTML5", "UpgradeGuide-HTML5"))
def test_helpsystem_xml_present_with_default_url(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    home_xml = (homemade_root / target_name / "Data" / "HelpSystem.xml").read_text(
        encoding="utf-8", errors="ignore"
    )
    assert "DefaultUrl" in home_xml or "defaulturl" in home_xml.lower()
    # Same file basename set under Data/ is a light chrome check
    home_data = {p.name for p in (homemade_root / target_name / "Data").iterdir()}
    exact_data = {p.name for p in (ground_truth_root / target_name / "Data").iterdir()}
    assert "HelpSystem.xml" in home_data
    assert "Tocs" in home_data
    # Homemade should not invent mystery top-level Data children madbuild lacks
    assert home_data <= exact_data | {"Search"}


@pytest.mark.ground_truth
def test_all_html5_targets_have_search_and_skins(
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    targets = discover_html5_targets(ground_truth_root)
    assert targets, "no HTML5 targets in Output_exact"
    for target_name in targets:
        home = homemade_root / target_name
        assert (home / "search.htm").is_file(), f"{target_name}: missing search.htm"
        assert (home / "Skins" / "Default" / "Stylesheets" / "Topic.css").is_file()
        assert (home / "Data" / "HelpSystem.xml").is_file()
