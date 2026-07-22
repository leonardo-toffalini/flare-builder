from __future__ import annotations

from pathlib import Path

from lxml import etree

from flare_builder.conditions import ConditionFilter, parse_conditions_attr
from flare_builder.models import TocEntry
from flare_builder.project import project_path

MADCAP_NS = {"MadCap": "http://www.madcapsoftware.com/Schemas/MadCap.xsd"}


def load_toc(project_root: Path, master_toc: str) -> list[TocEntry]:
    path = project_path(project_root, master_toc)
    tree = etree.parse(str(path))
    root = tree.getroot()
    return [_parse_entry(child) for child in root if _local(child.tag) == "TocEntry"]


def flatten_topics(
    entries: list[TocEntry],
    cond: ConditionFilter,
) -> list[TocEntry]:
    """Depth-first list of TOC entries that have a link and pass conditions."""
    result: list[TocEntry] = []

    def walk(items: list[TocEntry], depth: int = 0) -> None:
        for entry in items:
            tags = parse_conditions_attr(entry.conditions)
            # Also parse conditionTagExpression include tags as presence tags if simple
            if entry.condition_expression and not tags:
                # Best-effort: if expression is include[X], treat as tagged X
                from flare_builder.conditions import ConditionFilter as CF

                nested = CF.from_expression(entry.condition_expression)
                tags = list(nested.include)
            entry.depth = depth
            if entry.link and cond.allows(tags):
                result.append(entry)
            walk(entry.children, depth + 1)

    walk(entries)
    return result


def _parse_entry(elem: etree._Element) -> TocEntry:
    return TocEntry(
        title=elem.get("Title") or "",
        link=elem.get("Link"),
        children=[
            _parse_entry(child)
            for child in elem
            if _local(child.tag) == "TocEntry"
        ],
        break_type=elem.get("BreakType"),
        conditions=elem.get(f"{{{MADCAP_NS['MadCap']}}}conditions")
        or elem.get("conditions"),
        condition_expression=elem.get(f"{{{MADCAP_NS['MadCap']}}}conditionTagExpression")
        or elem.get("conditionTagExpression"),
    )


def _local(tag: str) -> str:
    if isinstance(tag, str) and "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return str(tag)
