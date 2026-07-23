"""1:1 comparison of guides/**/*.htm after converting both sides to Markdown.

Same path inventory / content structure as ``test_htm_one_to_one``, but each
topic is run through ``oi-html-to-markdown`` before equality is checked. Useful
for catching content drift while ignoring pure HTML markup differences.
Every mismatch fails the suite — fix the emitter; do not introduce topic skip lists.

Requires the optional ``parity`` dependency group
(``uv sync --extra dev --group parity``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("html_to_markdown")

from flare_builder.tests.compare_utils import (
    discover_html5_targets,
    find_htm_markdown_mismatches,
    format_htm_markdown_unified_diff,
    htm_path_diff,
    index_guides_htm,
)
from flare_builder.tests.conftest import HTML_TARGETS


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Parametrize over every HTML5 target in ground truth (CLI overrides apply)."""
    if metafunc.function.__name__ not in {
        "test_htm_markdown_paths_one_to_one",
        "test_htm_markdown_contents_one_to_one",
    }:
        return
    gt_override = metafunc.config.getoption("--ground-truth")
    project = Path(metafunc.config.getoption("--project-root")).resolve()
    exact_root = Path(gt_override).resolve() if gt_override else project / "Output_exact"
    targets = discover_html5_targets(exact_root) or HTML_TARGETS
    metafunc.parametrize("target_name", targets)


@pytest.mark.ground_truth
def test_htm_markdown_paths_one_to_one(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    exact_dir = ground_truth_root / target_name
    home_dir = homemade_root / target_name
    assert exact_dir.is_dir(), f"Missing ground truth: {exact_dir}"
    assert home_dir.is_dir(), f"Missing homemade output: {home_dir}"

    exact_topics = index_guides_htm(exact_dir)
    home_topics = index_guides_htm(home_dir)
    assert exact_topics, f"No guides/**/*.htm in ground truth {exact_dir}"
    assert home_topics, f"No guides/**/*.htm in homemade {home_dir}"

    only_exact, only_home = htm_path_diff(exact_topics, home_topics)
    assert not only_exact and not only_home, (
        f"{target_name}: .htm path sets are not 1:1 "
        f"(exact={len(exact_topics)}, homemade={len(home_topics)}); "
        f"only_in_exact={only_exact[:15]}{'…' if len(only_exact) > 15 else ''}; "
        f"only_in_homemade={only_home[:15]}{'…' if len(only_home) > 15 else ''}"
    )


@pytest.mark.ground_truth
def test_htm_markdown_contents_one_to_one(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    exact_topics = index_guides_htm(ground_truth_root / target_name)
    home_topics = index_guides_htm(homemade_root / target_name)
    common = sorted(set(exact_topics) & set(home_topics))
    assert common, f"{target_name}: no overlapping guides/**/*.htm paths"

    mismatches = find_htm_markdown_mismatches(exact_topics, home_topics)
    if not mismatches:
        return

    first = mismatches[0]
    sample_diff = format_htm_markdown_unified_diff(first.exact_path, first.home_path)
    preview = [
        f"{m.relpath} (exact={m.exact_chars} chars, homemade={m.home_chars} chars)"
        for m in mismatches[:20]
    ]
    more = f" … and {len(mismatches) - 20} more" if len(mismatches) > 20 else ""
    pytest.fail(
        f"{target_name}: {len(mismatches)} Markdown content mismatches. "
        f"Differing paths:\n  "
        + "\n  ".join(preview)
        + more
        + f"\n\nSample Markdown diff for {first.relpath}:\n{sample_diff}"
    )
