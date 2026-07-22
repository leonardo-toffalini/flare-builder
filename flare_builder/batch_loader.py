from __future__ import annotations

from pathlib import Path

from lxml import etree

from flare_builder.target_loader import find_target_file


def find_batch_file(project_root: Path, batch_name: str) -> Path:
    path = Path(batch_name)
    if path.is_file():
        return path.resolve()
    name = batch_name if batch_name.endswith(".flbat") else f"{batch_name}.flbat"
    candidates = [
        project_root / "Project" / "Targets" / name,
        project_root / name,
        Path(name).resolve(),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    # Also search under Targets
    matches = list((project_root / "Project" / "Targets").rglob(name))
    if matches:
        return matches[0]
    raise FileNotFoundError(f"Batch target not found: {batch_name}")


def load_batch_target_names(project_root: Path, batch_name: str) -> list[str]:
    """Return target names with Build='true' from a .flbat file."""
    path = find_batch_file(project_root, batch_name)
    tree = etree.parse(str(path))
    root = tree.getroot()
    names: list[str] = []
    for target in root.findall(".//Target"):
        if (target.get("Build") or "").lower() == "true":
            name = target.get("Name")
            if name:
                # .flbat stores the stem; resolve to the real .fltar path
                rel = f"Project/Targets/{name}.fltar"
                common_rel = f"Project/Targets/Common/{name}.fltar"
                try:
                    find_target_file(project_root, rel)
                    names.append(rel)
                except FileNotFoundError:
                    find_target_file(project_root, common_rel)
                    names.append(common_rel)
    if not names:
        raise ValueError(f"No Build=true targets in {path}")
    return names
