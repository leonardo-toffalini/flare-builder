from __future__ import annotations

from pathlib import Path

from lxml import etree

from flare_builder.models import TargetConfig


def find_target_file(project_root: Path, target_path: str) -> Path:
    """Resolve a target from an explicit path to a ``.fltar`` file.

    ``target_path`` must be an absolute path, a cwd-relative path, or a
    project-relative path (e.g. ``Project/Targets/FeatureGuide-HTML5`` or
    ``Project/Targets/FeatureGuide-HTML5.fltar``). Friendly names alone are
    not accepted.
    """
    raw = Path(target_path)

    def _candidates(base: Path) -> list[Path]:
        if base.suffix.lower() == ".fltar":
            return [base]
        return [base.with_suffix(".fltar"), Path(str(base) + ".fltar"), base]

    for base in (raw, project_root / raw):
        for candidate in _candidates(base):
            if candidate.is_file() and candidate.suffix.lower() == ".fltar":
                return candidate.resolve()

    raise FileNotFoundError(
        f"Target file not found: {target_path!r}. "
        "Pass a path to a .fltar file "
        "(e.g. Project/Targets/FeatureGuide-HTML5.fltar)."
    )

def load_target(project_root: Path, target_path: str) -> TargetConfig:
    path = find_target_file(project_root, target_path)
    tree = etree.parse(str(path))
    root = tree.getroot()

    variables: dict[str, str] = {}
    for var in root.findall("Variables/Variable"):
        name = var.get("Name")
        if name:
            variables[name.replace("/", ".")] = (var.text or "").strip()

    metas: dict[str, str] = {}
    for meta in root.findall("MetaTagList/meta"):
        mname = meta.get("name")
        content = meta.get("content")
        if mname and content is not None:
            metas[mname] = content

    return TargetConfig(
        name=path.stem,
        path=path,
        type=(root.get("Type") or "").strip(),
        master_toc=(root.get("MasterToc") or "").strip(),
        condition_expression=(root.get("ConditionTagExpression") or "").strip(),
        output_file=(root.get("OutputFile") or f"{path.stem}.html").strip(),
        master_stylesheet=root.get("MasterStylesheet"),
        master_page=root.get("MasterPage"),
        medium=root.get("Medium"),
        make_file_lower_case=(root.get("MakeFileLowerCase") or "").lower() == "true",
        patch_heading_levels=(root.get("PatchHeadingLevels") or "").lower()
        == "true",
        variables=variables,
        metas=metas,
    )
