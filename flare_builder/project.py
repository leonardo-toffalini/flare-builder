from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def resolve_project_root(project_path: str | Path) -> Path:
    path = Path(project_path).expanduser().resolve()
    if path.is_dir():
        candidates = list(path.glob("*.flprj"))
        if not candidates:
            raise FileNotFoundError(f"No .flprj found in {path}")
        path = candidates[0]
    if not path.is_file() or path.suffix.lower() != ".flprj":
        raise FileNotFoundError(f"Not a Flare project file: {path}")
    return path.parent


def project_path(project_root: Path, flare_path: str) -> Path:
    """Resolve a Flare project-relative path like /Content/foo.htm."""
    cleaned = flare_path.replace("\\", "/").lstrip("/")
    return (project_root / cleaned).resolve()
