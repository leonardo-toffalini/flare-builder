from __future__ import annotations

from pathlib import Path


PROXY_LINK_MARKERS = (
    "proxy",
    "titlepage",
    "tableofcontents",
    "glossaryproxy",
    "indexproxy",
)


def is_proxy_or_front_matter(link: str | None) -> bool:
    if not link:
        return True
    name = Path(link).name.lower()
    return any(m in name for m in PROXY_LINK_MARKERS)


def content_rel_to_web_path(project_root: Path, topic_path: Path, *, make_lower: bool) -> str:
    """Map Content/Guides/FeatureGuide/foo.htm → guides/featureguide/foo.htm."""
    rel = topic_path.resolve().relative_to(project_root.resolve()).as_posix()
    if rel.lower().startswith("content/"):
        rel = rel[len("content/") :]
    if make_lower:
        rel = rel.lower()
    return rel


def web_path_to_href(web_path: str) -> str:
    return "/" + web_path.lstrip("/")


def path_to_help_system(web_path: str) -> str:
    """Relative path from a topic file up to the help-system root."""
    depth = len(Path(web_path).parts) - 1
    if depth <= 0:
        return ""
    return "../" * depth
