from __future__ import annotations

import logging
from pathlib import Path

from lxml import etree

from flare_builder.project import project_path

logger = logging.getLogger(__name__)

MADCAP = "http://www.madcapsoftware.com/Schemas/MadCap.xsd"
_WARNED: set[str] = set()


def _warn_once(key: str, message: str) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        logger.warning(message)


def inline_snippets(doc: etree._Element, project_root: Path, topic_path: Path) -> None:
    """Replace MadCap:snippetBlock / snippetText with snippet body content."""
    # Multiple passes for nested snippets
    for _ in range(10):
        nodes = list(
            doc.xpath(
                ".//*[local-name()='snippetBlock' or local-name()='snippetText']"
            )
        )
        if not nodes:
            break
        for node in nodes:
            src = (
                node.get("src")
                or node.get(f"{{{MADCAP}}}src")
                or node.get("{http://www.w3.org/1999/xhtml}src")
            )
            if not src:
                _remove_keep_tail(node)
                continue
            snippet_path = _resolve_snippet(project_root, topic_path, src)
            if snippet_path is None or not snippet_path.is_file():
                _warn_once(
                    f"snippet-missing:{src}",
                    f"Snippet not found: {src} (from {topic_path})",
                )
                _remove_keep_tail(node)
                continue
            try:
                snippet_tree = etree.parse(str(snippet_path))
            except etree.XMLSyntaxError as exc:
                _warn_once(
                    f"snippet-bad:{src}",
                    f"Unreadable snippet {src}: {exc}",
                )
                _remove_keep_tail(node)
                continue
            body = snippet_tree.find(".//{*}body")
            parent = node.getparent()
            if parent is None:
                continue
            index = list(parent).index(node)
            local = node.tag.rsplit("}", 1)[-1]
            if body is not None:
                # Preserve body text (common for snippetText) and element children
                pieces: list = []
                if body.text and body.text.strip():
                    pieces.append(("text", body.text))
                for child in list(body):
                    pieces.append(("el", child))
                if local == "snippetText" and len(pieces) == 1 and pieces[0][0] == "text":
                    # Inline pure-text snippet into surrounding text
                    text = pieces[0][1]
                    prev = node.getprevious()
                    if prev is not None:
                        prev.tail = (prev.tail or "") + text + (node.tail or "")
                    else:
                        parent.text = (parent.text or "") + text + (node.tail or "")
                    # Also move any inline element children after text if mixed
                    parent.remove(node)
                    continue
                inserted = 0
                if body.text:
                    # Represent leading text via a temporary span unwrapped later
                    span = etree.Element("span")
                    span.text = body.text
                    parent.insert(index, span)
                    inserted += 1
                for child in list(body):
                    parent.insert(index + inserted, child)
                    inserted += 1
                # Unwrap temporary spans created for body.text
                for maybe_span in list(parent)[index : index + inserted]:
                    if (
                        isinstance(maybe_span.tag, str)
                        and maybe_span.tag.rsplit("}", 1)[-1] == "span"
                        and not maybe_span.attrib
                        and len(maybe_span) == 0
                    ):
                        _unwrap_text_span(maybe_span)
            _remove_keep_tail(node)


def _unwrap_text_span(node: etree._Element) -> None:
    parent = node.getparent()
    if parent is None:
        return
    text = node.text or ""
    if node.tail:
        text += node.tail
    prev = node.getprevious()
    if prev is not None:
        prev.tail = (prev.tail or "") + text
    else:
        parent.text = (parent.text or "") + text
    parent.remove(node)


def _resolve_snippet(project_root: Path, topic_path: Path, src: str) -> Path | None:
    src = src.replace("\\", "/")
    if src.startswith("/"):
        path = project_path(project_root, src)
        if path.is_file():
            return path
    else:
        candidate = (topic_path.parent / src).resolve()
        if candidate.is_file():
            return candidate
        # Project-rooted relative
        rooted = project_path(project_root, src.lstrip("/"))
        if rooted.is_file():
            return rooted

    # Bare filename / relative miss: search under Content/**/Snippets
    name = Path(src).name
    matches = list(project_root.glob(f"Content/**/Snippets/**/{name}"))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        # Prefer same guide folder as topic when possible
        topic_parts = topic_path.parts
        for m in matches:
            if any(p in m.parts for p in topic_parts if p.endswith("Guide") or p == "shared"):
                return m
        return matches[0]
    return None


def _remove_keep_tail(node: etree._Element) -> None:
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
