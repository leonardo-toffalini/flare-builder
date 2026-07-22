from __future__ import annotations

import logging
from pathlib import Path

from lxml import etree

from flare_builder.conditions import ConditionFilter, parse_conditions_attr
from flare_builder.snippets import inline_snippets
from flare_builder.variables import VariableStore

logger = logging.getLogger(__name__)

MADCAP = "http://www.madcapsoftware.com/Schemas/MadCap.xsd"
_WARNED: set[str] = set()

_PROXY_LOCAL_NAMES = {
    "tocProxy",
    "glossaryProxy",
    "indexProxy",
    "bodyProxy",
    "breadcrumbsProxy",
    "topicToolbarProxy",
    "miniTocProxy",
    "conceptLink",
    "keywordLink",
    "relatedTopics",
    "dropDown",
    "dropDownHead",
    "dropDownHotspot",
    "dropDownBody",
    "conditionalText",
}


def _warn_once(key: str, message: str) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        logger.warning(message)


def transform_topic(
    topic_path: Path,
    project_root: Path,
    variables: VariableStore,
    cond: ConditionFilter,
) -> etree._Element | None:
    """Load and transform a topic; return html root or None if excluded."""
    try:
        tree = etree.parse(str(topic_path))
    except etree.XMLSyntaxError as exc:
        logger.error("Failed to parse %s: %s", topic_path, exc)
        return None

    root = tree.getroot()

    # Topic-level conditions
    topic_tags = _element_condition_tags(root)
    body = root.find(".//{*}body")
    if body is not None:
        topic_tags = topic_tags or _element_condition_tags(body)
    if not cond.allows(topic_tags):
        return None

    apply_conditions(root, cond)
    inline_snippets(root, project_root, topic_path)
    # Conditions again inside snippets
    apply_conditions(root, cond)
    expand_variables(root, variables)
    resolve_xrefs(root, topic_path, project_root)
    expand_conditional_text(root, cond)
    strip_unsupported(root)
    strip_madcap_attrs(root)
    return root


def patch_heading_levels(root: etree._Element, depth: int) -> None:
    """Shift outline headings by TOC depth (Flare PatchHeadingLevels).

    Nested TOC topics demote h1→h2, etc. Headings with ``mc-heading-level: 0``
    in the stylesheet (h5/h6 here) are left unchanged. Matches madbuild PDF
    where child-topic titles render as OIGray 20pt left-aligned, not print h1.
    """
    if depth <= 0:
        return
    body = root.find(".//{*}body")
    if body is None:
        body = root
    # Collect first so nested renames don't affect iteration
    nodes: list[tuple[etree._Element, int]] = []
    for el in body.iter():
        if not isinstance(el.tag, str):
            continue
        local = el.tag.rsplit("}", 1)[-1].lower()
        if len(local) == 2 and local[0] == "h" and local[1].isdigit():
            level = int(local[1])
            if 1 <= level <= 4:
                nodes.append((el, level))
    for el, level in nodes:
        new_level = min(level + depth, 6)
        ns = ""
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            ns = el.tag.split("}")[0] + "}"
        el.tag = f"{ns}h{new_level}"


def apply_conditions(root: etree._Element, cond: ConditionFilter) -> None:
    for node in list(root.iter()):
        if not isinstance(node.tag, str):
            continue
        tags = _element_condition_tags(node)
        if tags and not cond.allows(tags):
            _remove_node(node)


def _element_condition_tags(node: etree._Element) -> list[str]:
    tags: list[str] = []
    for attr in (
        f"{{{MADCAP}}}conditions",
        "conditions",
        f"{{{MADCAP}}}Conditions",
    ):
        if attr in node.attrib:
            tags.extend(parse_conditions_attr(node.attrib[attr]))
    expr = node.get(f"{{{MADCAP}}}conditionTagExpression") or node.get(
        "conditionTagExpression"
    )
    if expr:
        nested = ConditionFilter.from_expression(expr)
        # For include-only expressions on content, treat include tags as the tag set
        if nested.include:
            tags.extend(nested.include)
        if nested.exclude:
            # content that self-excludes against empty target include is odd; skip
            pass
    return tags


def expand_variables(root: etree._Element, variables: VariableStore) -> None:
    # MadCap:variable elements
    for node in list(
        root.xpath(".//*[local-name()='variable']")
    ):
        name = node.get("name") or node.get(f"{{{MADCAP}}}name")
        value = variables.get(name or "")
        parent = node.getparent()
        if parent is None:
            continue
        text = value
        prev = node.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + text + (node.tail or "")
        else:
            parent.text = (parent.text or "") + text + (node.tail or "")
        parent.remove(node)

    # Bracket variables in all text/tails/attrs
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        if node.text:
            node.text = variables.resolve_text(node.text)
        if node.tail:
            node.tail = variables.resolve_text(node.tail)
        for attr, val in list(node.attrib.items()):
            if val and "[%=" in val:
                node.attrib[attr] = variables.resolve_text(val)


def resolve_xrefs(root: etree._Element, topic_path: Path, project_root: Path) -> None:
    for node in list(root.xpath(".//*[local-name()='xref']")):
        href = node.get("href") or node.get(f"{{{MADCAP}}}href") or ""
        text = _xref_text(node, href, topic_path)
        a = etree.Element("a")
        a.set("href", _rewrite_href(href))
        a.text = text
        a.tail = node.tail
        parent = node.getparent()
        if parent is None:
            continue
        parent.replace(node, a)


def _xref_text(node: etree._Element, href: str, topic_path: Path) -> str:
    # Existing text content inside xref
    parts: list[str] = []
    if node.text:
        parts.append(node.text.strip())
    for child in node:
        if child.text:
            parts.append(child.text.strip())
        if child.tail:
            parts.append(child.tail.strip())
    joined = " ".join(p for p in parts if p)
    if joined:
        return joined
    # Fallback: filename stem
    target = href.split("#")[0]
    if target:
        return Path(target).stem.replace("-", " ")
    return "link"


def _rewrite_href(href: str) -> str:
    if not href:
        return "#"
    # Keep relative links; strip madcap schemes later if needed
    return href


def expand_conditional_text(root: etree._Element, cond: ConditionFilter) -> None:
    for node in list(root.xpath(".//*[local-name()='conditionalText']")):
        tags = _element_condition_tags(node)
        if not cond.allows(tags):
            _remove_node(node)
            continue
        _unwrap_or_remove(node)


def strip_unsupported(root: etree._Element) -> None:
    for node in list(root.iter()):
        if not isinstance(node.tag, str):
            continue
        local = node.tag.rsplit("}", 1)[-1]
        if local in _PROXY_LOCAL_NAMES:
            _warn_once(f"proxy:{local}", f"Unsupported MadCap element stripped: {local}")
            # For dropDown* keep text content by unwrapping body-like content
            if local.startswith("dropDown"):
                _unwrap_or_remove(node)
            else:
                _remove_node(node)


def strip_madcap_attrs(root: etree._Element) -> None:
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        for attr in list(node.attrib):
            if "madcapsoftware.com" in attr or attr.startswith("MadCap:"):
                del node.attrib[attr]
            elif attr in ("conditions", "conditionTagExpression"):
                del node.attrib[attr]
        if MADCAP in node.tag:
            local = node.tag.rsplit("}", 1)[-1]
            if local not in ("html", "head", "body"):
                node.tag = "span"


def topic_title(root: etree._Element, fallback: str) -> str:
    for xpath in (".//{*}h1", ".//{*}title"):
        el = root.find(xpath)
        if el is not None:
            text = "".join(el.itertext()).strip()
            if text:
                return text
    return fallback


def extract_body_inner(root: etree._Element) -> str:
    body = root.find(".//{*}body")
    if body is None:
        return ""
    parts: list[str] = []
    if body.text:
        parts.append(body.text)
    for child in body:
        parts.append(
            etree.tostring(child, encoding="unicode", method="html")
        )
    return "".join(parts)


def _unwrap_or_remove(node: etree._Element) -> None:
    parent = node.getparent()
    if parent is None:
        return
    index = list(parent).index(node)
    children = list(node)
    if node.text:
        prev = node.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + node.text
        else:
            parent.text = (parent.text or "") + node.text
    for i, child in enumerate(children):
        parent.insert(index + i, child)
    if node.tail:
        if children:
            children[-1].tail = (children[-1].tail or "") + node.tail
        else:
            prev = node.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or "") + node.tail
            else:
                parent.text = (parent.text or "") + node.tail
    parent.remove(node)


def _remove_node(node: etree._Element) -> None:
    parent = node.getparent()
    if parent is None:
        return
    if node.tail:
        prev = node.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + node.tail
        else:
            parent.text = (parent.text or "") + node.tail
    parent.remove(node)
