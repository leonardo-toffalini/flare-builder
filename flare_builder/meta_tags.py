"""Load and merge Flare meta tag sets with target overrides."""

from __future__ import annotations

from pathlib import Path

from lxml import etree

from flare_builder.variables import VariableStore

DEFAULT_META_SET = Path("Project/Advanced/Meta Tag Sets/CommonMetaTags.flmeta")


def load_meta_set(project_root: Path, rel: Path | str = DEFAULT_META_SET) -> dict[str, str]:
    path = project_root / rel
    if not path.is_file():
        return {}
    try:
        tree = etree.parse(str(path))
    except etree.XMLSyntaxError:
        return {}
    out: dict[str, str] = {}
    for meta in tree.getroot().findall("meta"):
        name = meta.get("name")
        if not name:
            continue
        content = meta.get("content")
        if content is None:
            content = ""
        out[name] = content
    return out


def merge_metas(
    project_root: Path,
    target_metas: dict[str, str],
    variables: VariableStore,
) -> dict[str, str]:
    """CommonMetaTags defaults, overlaid by target MetaTagList, then resolved.

    Empty values are dropped (madbuild omits empty meta tags).
    """
    merged = load_meta_set(project_root)
    merged.update(target_metas)
    resolved: dict[str, str] = {}
    for key, value in merged.items():
        text = variables.resolve_text(value).strip()
        if text:
            resolved[key] = text
    return resolved
