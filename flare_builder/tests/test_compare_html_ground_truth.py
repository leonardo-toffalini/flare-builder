"""Compare homemade HTML5 output to madbuild ground truth in Output_exact."""

from __future__ import annotations

from pathlib import Path

import pytest

from flare_builder.tests.compare_utils import (
    index_topics,
    score_topic,
    topic_coverage,
)

DEFAULT_HTML_TARGETS = (
    "FeatureGuide-HTML5",
    "UpgradeGuide-HTML5",
)

# MVP thresholds: layouts differ; content token overlap is the signal.
MIN_TOPIC_COVERAGE = 0.90
MIN_MEDIAN_TOKEN_RECALL = 0.85
MIN_FRAC_GOOD_TOPICS = 0.85  # share of topics with token_recall >= GOOD_TOKEN_RECALL
GOOD_TOKEN_RECALL = 0.70
MIN_TOPIC_CHARS = 40  # skip near-empty topics for similarity stats


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", DEFAULT_HTML_TARGETS)
def test_html_topic_coverage_vs_madbuild(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    exact_dir = ground_truth_root / target_name
    home_dir = homemade_root / target_name
    assert exact_dir.is_dir(), f"Missing ground truth: {exact_dir}"
    assert home_dir.is_dir(), f"Missing homemade output: {home_dir}"

    exact_topics = index_topics(exact_dir, homemade=False)
    home_topics = index_topics(home_dir, homemade=True)
    assert exact_topics, f"No topics in ground truth {exact_dir}"
    assert home_topics, f"No topics in homemade {home_dir}"

    coverage, missing = topic_coverage(exact_topics, home_topics)
    assert coverage >= MIN_TOPIC_COVERAGE, (
        f"{target_name}: topic coverage {coverage:.3f} < {MIN_TOPIC_COVERAGE}; "
        f"missing {len(missing)} e.g. {missing[:10]}"
    )


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", DEFAULT_HTML_TARGETS)
def test_html_topic_text_vs_madbuild(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    exact_topics = index_topics(ground_truth_root / target_name, homemade=False)
    home_topics = index_topics(homemade_root / target_name, homemade=True)
    common = sorted(set(exact_topics) & set(home_topics))
    assert common, f"{target_name}: no overlapping topic basenames"

    scores = []
    for name in common:
        score = score_topic(exact_topics[name], home_topics[name])
        if score.exact_chars < MIN_TOPIC_CHARS:
            continue
        scores.append(score)

    assert scores, f"{target_name}: no scorable overlapping topics"

    recalls = sorted(s.token_recall for s in scores)
    mid = recalls[len(recalls) // 2]
    good = sum(1 for r in recalls if r >= GOOD_TOKEN_RECALL) / len(recalls)
    worst = sorted(scores, key=lambda s: s.token_recall)[:8]

    assert mid >= MIN_MEDIAN_TOKEN_RECALL, (
        f"{target_name}: median token recall {mid:.3f} < {MIN_MEDIAN_TOKEN_RECALL}; "
        f"worst={[ (s.basename, round(s.token_recall, 3)) for s in worst ]}"
    )
    assert good >= MIN_FRAC_GOOD_TOPICS, (
        f"{target_name}: only {good:.3f} of topics have token recall "
        f">= {GOOD_TOKEN_RECALL} (need {MIN_FRAC_GOOD_TOPICS})"
    )


@pytest.mark.ground_truth
def test_html_conditions_strip_donotpublish(
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_html_builds: None,
) -> None:
    """Homemade HTML must not publish DoNotPublish editorial markers."""
    home_dir = homemade_root / "FeatureGuide-HTML5"
    assert home_dir.is_dir()
    hits = []
    for path in home_dir.glob("*.htm"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "FIXME: This topic needs editorial review" in text:
            hits.append(path.name)
    assert not hits, f"DoNotPublish text leaked into: {hits[:10]}"
