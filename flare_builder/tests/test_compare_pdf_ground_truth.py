"""Compare homemade PDF output to madbuild ground truth in Output_exact."""

from __future__ import annotations

from pathlib import Path

import pytest

from flare_builder.tests.compare_utils import find_pdf

DEFAULT_PDF_TARGETS = (
    "FeatureGuide-PDF",
    "UpgradeGuide-PDF",
)

# Homemade PDFs are simpler (no Flare page layouts); require a substantial file
# relative to madbuild, not byte identity.
MIN_SIZE_RATIO = 0.25
MIN_ABSOLUTE_BYTES = 50_000


@pytest.mark.ground_truth
@pytest.mark.parametrize("target_name", DEFAULT_PDF_TARGETS)
def test_pdf_exists_and_comparable_size(
    target_name: str,
    ground_truth_root: Path,
    homemade_root: Path,
    ensure_pdf_builds: None,
) -> None:
    exact_pdf = find_pdf(ground_truth_root / target_name)
    home_pdf = find_pdf(homemade_root / target_name)

    assert exact_pdf is not None, f"No PDF in ground truth {target_name}"
    assert home_pdf is not None, f"No PDF in homemade {target_name}"

    exact_size = exact_pdf.stat().st_size
    home_size = home_pdf.stat().st_size
    assert home_size >= MIN_ABSOLUTE_BYTES, (
        f"{target_name}: homemade PDF too small ({home_size} bytes)"
    )
    ratio = home_size / exact_size if exact_size else 0.0
    assert ratio >= MIN_SIZE_RATIO, (
        f"{target_name}: homemade PDF size ratio {ratio:.3f} < {MIN_SIZE_RATIO} "
        f"({home_size} vs exact {exact_size})"
    )
