from __future__ import annotations

import getpass
import os
from pathlib import Path

import pytest

from flare_builder.build import build_target
from flare_builder.tests.compare_utils import discover_html5_targets

# Package lives at oi/flare_builder/; Flare projects are siblings under oi/
# (e.g. oi/ARS-docs). Override with FLARE_PROJECT_ROOT or --project-root.
_BUILDER_ROOT = Path(__file__).resolve().parents[2]
_OI_ROOT = _BUILDER_ROOT.parent
_DEFAULT_PROJECT = Path(
    os.environ.get("FLARE_PROJECT_ROOT", str(_OI_ROOT / "ARS-docs"))
).resolve()

PROJECT_ROOT = _DEFAULT_PROJECT
GROUND_TRUTH_ROOT = PROJECT_ROOT / "Output_exact"
HOMEMADE_ROOT = PROJECT_ROOT / "Output" / getpass.getuser()

# Fallback when Output_exact is not present at collection time.
_FALLBACK_HTML_TARGETS = (
    "FeatureGuide-HTML5",
    "UpgradeGuide-HTML5",
)
HTML_TARGETS = discover_html5_targets(GROUND_TRUTH_ROOT) or _FALLBACK_HTML_TARGETS
PDF_TARGETS = (
    "FeatureGuide-PDF",
    "UpgradeGuide-PDF",
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--project-root",
        action="store",
        default=str(PROJECT_ROOT),
        help="Path to Flare project root (directory containing .flprj)",
    )
    parser.addoption(
        "--ground-truth",
        action="store",
        default=None,
        help="Path to madbuild Output_exact directory",
    )
    parser.addoption(
        "--homemade-output",
        action="store",
        default=None,
        help="Path to homemade Output/<user> directory",
    )
    parser.addoption(
        "--rebuild-homemade",
        action="store_true",
        default=False,
        help="Rebuild homemade targets before comparing",
    )


@pytest.fixture(scope="session")
def project_root(pytestconfig: pytest.Config) -> Path:
    root = Path(pytestconfig.getoption("--project-root")).resolve()
    if not root.is_dir():
        pytest.skip(f"Flare project root not found at {root}")
    if not any(root.glob("*.flprj")):
        pytest.skip(f"No .flprj in {root}")
    return root


@pytest.fixture(scope="session")
def ground_truth_root(
    project_root: Path,
    pytestconfig: pytest.Config,
) -> Path:
    override = pytestconfig.getoption("--ground-truth")
    root = Path(override).resolve() if override else project_root / "Output_exact"
    if not root.is_dir():
        pytest.skip(
            f"Ground truth not found at {root}. "
            "Unzip Output_exact.zip or pass --ground-truth."
        )
    return root


@pytest.fixture(scope="session")
def homemade_root(
    project_root: Path,
    pytestconfig: pytest.Config,
) -> Path:
    override = pytestconfig.getoption("--homemade-output")
    if override:
        return Path(override).resolve()
    return project_root / "Output" / getpass.getuser()


@pytest.fixture(scope="session")
def html_targets(ground_truth_root: Path) -> tuple[str, ...]:
    """Every ``*-HTML5`` target under ground truth (or collection-time fallback)."""
    found = discover_html5_targets(ground_truth_root)
    return found if found else HTML_TARGETS


@pytest.fixture(scope="session")
def ensure_html_builds(
    project_root: Path,
    homemade_root: Path,
    html_targets: tuple[str, ...],
    pytestconfig: pytest.Config,
) -> None:
    rebuild = bool(pytestconfig.getoption("--rebuild-homemade"))
    for name in html_targets:
        out = homemade_root / name
        if rebuild or not out.is_dir() or not any(out.rglob("*.htm")):
            result = build_target(
                project_root,
                f"Project/Targets/{name}.fltar",
            )
            assert result.success, f"Failed to build {name}: {result.error}"


@pytest.fixture(scope="session")
def ensure_pdf_builds(
    project_root: Path,
    homemade_root: Path,
    pytestconfig: pytest.Config,
) -> None:
    rebuild = bool(pytestconfig.getoption("--rebuild-homemade"))
    for name in PDF_TARGETS:
        out = homemade_root / name
        has_pdf = out.is_dir() and any(out.glob("*.pdf"))
        if rebuild or not has_pdf:
            result = build_target(
                project_root,
                f"Project/Targets/{name}.fltar",
            )
            assert result.success, f"Failed to build {name}: {result.error}"
