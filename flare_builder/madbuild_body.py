"""Emit madbuild-shaped topic body HTML via text-preserving transforms.

Madbuild keeps source whitespace and replaces MadCap markers in place. DOM
round-trips (lxml tostring) add xmlns noise and destroy indentation, so HTML5
topic bodies are produced from the source text instead.
"""

from __future__ import annotations

import html
import logging
import os
import re
from pathlib import Path

from flare_builder.conditions import ConditionFilter, parse_conditions_attr
from flare_builder.project import project_path
from flare_builder.snippets import _resolve_snippet
from flare_builder.variables import VariableStore

logger = logging.getLogger(__name__)

_BODY_RE = re.compile(r"<body\b[^>]*>(.*)</body>", re.IGNORECASE | re.DOTALL)
_SNIPPET_RE = re.compile(
    r"<MadCap:(snippetBlock|snippetText)\b([^>]*)\s*(?:/>|>\s*</MadCap:\1>)",
    re.IGNORECASE,
)
_VAR_RE = re.compile(
    r"<MadCap:variable\b([^>]*)\s*(?:/>|></MadCap:variable>)",
    re.IGNORECASE,
)
_XREF_RE = re.compile(
    r"<MadCap:xref\b([^>]*)>(.*?)</MadCap:xref>",
    re.IGNORECASE | re.DOTALL,
)
_AUTONUM_ATTR_RE = re.compile(
    r'\s+MadCap:autonum="([^"]*)"',
    re.IGNORECASE,
)
_IMG_SRC_RE = re.compile(r'\bsrc="([^"]+)"', re.IGNORECASE)
_DEFAULT_XREF_FORMAT = "{color #016b91;}{paratext}{/color}"
_COND_TEXT_RE = re.compile(
    r"<MadCap:conditionalText\b([^>]*)>(.*?)</MadCap:conditionalText>",
    re.IGNORECASE | re.DOTALL,
)
_ATTR_RE = re.compile(r'([:\w.-]+)\s*=\s*"([^"]*)"')
_MADCAP_ATTR_RE = re.compile(
    r"\s+MadCap:(?:conditions|conditionTagExpression| conditionalText)[^\s=]*=\"[^\"]*\"",
    re.IGNORECASE,
)
# Broader strip of MadCap:* attributes after transforms
_ANY_MADCAP_ATTR_RE = re.compile(r"\s+MadCap:[A-Za-z0-9_-]+=\"[^\"]*\"", re.IGNORECASE)
_CONDITIONS_ON_TAG_RE = re.compile(
    r"MadCap:conditions\s*=\s*\"([^\"]*)\"",
    re.IGNORECASE,
)


def emit_madbuild_body(
    topic_path: Path,
    project_root: Path,
    variables: VariableStore,
    cond: ConditionFilter,
    *,
    autonum_counters: dict[str, int] | None = None,
    built_topics: frozenset[Path] | None = None,
) -> str | None:
    """Return indented body inner HTML matching madbuild, or None if excluded.

    ``autonum_counters`` is shared across topics (TOC order) so Figure/Table
    numbers stay globally sequential like madbuild.

    ``built_topics`` is the set of resolved topic paths included in this HTML5
    target. Xrefs to topics outside that set degrade to a colored span (no
    ``<a>``), matching madbuild.
    """
    try:
        raw = topic_path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.error("Cannot read %s: %s", topic_path, exc)
        return None

    # Topic-level conditions on <html> or <body>
    if not _topic_allowed(raw, cond):
        return None

    counters = autonum_counters if autonum_counters is not None else {}

    # Drop conditioned snippet includes before expand; filter again after so
    # conditioned content introduced by snippets is also removed.
    text = _remove_excluded_elements(raw, cond)
    for _ in range(12):
        nxt = _expand_snippets_once(text, project_root, topic_path, cond)
        if nxt == text:
            break
        text = nxt

    text = _remove_excluded_elements(text, cond)
    # Xrefs before variable spans so link text gets plain resolved values
    text = _expand_xrefs(
        text, project_root, topic_path, variables, built_topics=built_topics
    )
    text = _expand_conditional_text(text, cond)
    text = _expand_variables(text, variables, cond)
    text = _expand_code_snippets(text)
    text = _apply_autonumbers(text, counters)
    text = _number_ordered_lists(text)
    text = _expand_compact_list_items(text)
    text = _unwrap_nested_note_paragraphs(text)
    text = _expand_dropdowns(text)
    text = _tabs_to_spaces(text)
    text = _lowercase_local_asset_paths(text)
    text = _lowercase_style_urls(text)
    text = _strip_madcap_attrs(text)
    text = variables.resolve_text(text)

    match = _BODY_RE.search(text)
    if not match:
        return ""
    inner = match.group(1)
    # Drop leading/trailing blank lines; keep internal whitespace
    lines = inner.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    # Nest under #mc-main-content (+4 spaces, matching madbuild).
    # Do not indent continuation lines inside <pre> — madbuild leaves those flush.
    return _indent_body_for_mc_main(lines)


def _indent_body_for_mc_main(lines: list[str]) -> str:
    """Add 4-space nest indent, leaving <pre> continuation lines untouched."""
    out: list[str] = []
    in_pre = False
    for line in lines:
        if in_pre:
            out.append(line)
            if re.search(r"</pre\s*>", line, re.IGNORECASE):
                in_pre = False
            continue
        out.append(("    " + line) if line.strip() else line)
        if re.search(r"<pre\b", line, re.IGNORECASE) and not re.search(
            r"</pre\s*>", line, re.IGNORECASE
        ):
            in_pre = True
    return "\n".join(out)


def _topic_allowed(raw: str, cond: ConditionFilter) -> bool:
    for pattern in (
        r"<html\b[^>]*MadCap:conditions=\"([^\"]*)\"",
        r"<body\b[^>]*MadCap:conditions=\"([^\"]*)\"",
    ):
        m = re.search(pattern, raw, re.IGNORECASE)
        if m and not cond.allows(parse_conditions_attr(m.group(1))):
            return False
    return True


def _attrs(attr_blob: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in _ATTR_RE.finditer(attr_blob)}


def _raw_conditions(attrs: dict[str, str]) -> str:
    """Prefer runtime ``data-mc-conditions``, then MadCap / bare ``conditions``."""
    return (
        attrs.get("data-mc-conditions")
        or attrs.get("MadCap:conditions")
        or attrs.get("conditions")
        or ""
    )


def _expand_snippets_once(
    text: str,
    project_root: Path,
    topic_path: Path,
    cond: ConditionFilter,
) -> str:
    def repl(match: re.Match[str]) -> str:
        kind = match.group(1)
        attrs = _attrs(match.group(2))
        tags = parse_conditions_attr(_raw_conditions(attrs))
        if tags and not cond.allows(tags):
            return ""
        src = attrs.get("src") or attrs.get("MadCap:src") or ""
        if not src:
            return ""
        snippet_path = _resolve_snippet(project_root, topic_path, src)
        if snippet_path is None or not snippet_path.is_file():
            logger.warning("Snippet not found: %s (from %s)", src, topic_path)
            return ""
        try:
            snippet_raw = snippet_path.read_text(encoding="utf-8")
        except OSError:
            return ""
        body_m = _BODY_RE.search(snippet_raw)
        if not body_m:
            return ""
        body_inner = _retarget_snippet_paths(body_m.group(1), snippet_path, topic_path)
        # Determine indent of the snippet tag line
        start = match.start()
        line_start = text.rfind("\n", 0, start) + 1
        tag_indent = text[line_start:start]
        if kind.lower() == "snippettext":
            # Inline: collapse to text/markup without surrounding newlines.
            # Madbuild unwraps a lone wrapping <p> when the snippet is used
            # inline (snippetText), so callers keep their own paragraph.
            # Same for a lone Note div wrapping a single paragraph.
            # Nested snippetBlock siblings are ignored for snippetText.
            collapsed = body_inner.strip()
            collapsed = re.sub(
                r"<MadCap:snippetBlock\b[^>]*(?:/\s*>|>\s*</MadCap:snippetBlock>)",
                "",
                collapsed,
                flags=re.IGNORECASE,
            )
            collapsed = collapsed.strip()
            # Top-level <p>s only → join inners (madbuild flattens for snippetText)
            paragraphs = re.findall(
                r"<p\b[^>]*>(.*?)</p>",
                collapsed,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if paragraphs and re.fullmatch(
                r"(?:\s*<p\b[^>]*>.*?</p>\s*)+",
                collapsed,
                flags=re.IGNORECASE | re.DOTALL,
            ):
                collapsed = "".join(p.strip() for p in paragraphs)
            else:
                m = re.fullmatch(
                    r'<div\b[^>]*class="Note"[^>]*>\s*<p\b[^>]*>(.*?)</p>\s*</div>',
                    collapsed,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                if m:
                    collapsed = m.group(1).strip()
            return collapsed
        return _reindent_fragment(body_inner, tag_indent)

    return _SNIPPET_RE.sub(repl, text)


_SNIPPET_PATH_ATTR_RE = re.compile(r'\b(src|href)="([^"]+)"', re.IGNORECASE)


def _retarget_snippet_paths(
    body: str,
    snippet_path: Path,
    topic_path: Path,
) -> str:
    """Rewrite relative src/href in a snippet so they resolve from the topic.

    Madbuild retargets snippet-relative paths (images, xrefs, nested snippet
    src) to the including topic's directory.
    """

    def repl(match: re.Match[str]) -> str:
        attr = match.group(1)
        val = match.group(2)
        if not val or val.startswith(
            ("http://", "https://", "mailto:", "#", "data:", "javascript:")
        ):
            return match.group(0)
        ref = val.replace("\\", "/")
        path_part, sep, anchor = ref.partition("#")
        if not path_part or path_part.startswith("/"):
            return match.group(0)
        try:
            absolute = (snippet_path.parent / path_part).resolve()
            new_rel = Path(
                os.path.relpath(absolute, start=topic_path.parent)
            ).as_posix()
        except (OSError, ValueError):
            return match.group(0)
        return f'{attr}="{new_rel}{sep}{anchor}"'

    return _SNIPPET_PATH_ATTR_RE.sub(repl, body)


def _reindent_fragment(fragment: str, tag_indent: str) -> str:
    """Place snippet body children at the snippet tag's indentation.

    The regex match starts at ``<``, so the source line's leading indent remains
    in the surrounding text. Only the first line of the replacement is left
    unindented; continuation lines use ``tag_indent``.
    """
    lines = fragment.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return ""

    def lead_ws(s: str) -> str:
        return s[: len(s) - len(s.lstrip(" \t"))]

    non_empty = [ln for ln in lines if ln.strip()]
    common = lead_ws(non_empty[0])
    for ln in non_empty[1:]:
        ws = lead_ws(ln)
        while common and not ws.startswith(common):
            common = common[:-1]
    out_lines: list[str] = []
    for i, ln in enumerate(lines):
        if not ln.strip():
            out_lines.append("")
            continue
        stripped = (
            ln[len(common) :] if common and ln.startswith(common) else ln.lstrip(" \t")
        )
        if i == 0:
            out_lines.append(stripped)
        else:
            out_lines.append(tag_indent + stripped)
    return "\n".join(out_lines)


def _replace_conditions_attr(text: str, match: re.Match[str]) -> str:
    """Convert ``MadCap:conditions`` to ``data-mc-conditions`` without doubling spaces."""
    start = match.start()
    # MadCap:conditions is usually preceded by a single space already.
    if start > 0 and text[start - 1].isspace():
        replacement = f'data-mc-conditions="{match.group(1)}"'
    else:
        replacement = f' data-mc-conditions="{match.group(1)}"'
    return text[:start] + replacement + text[match.end() :]


def _should_drop_conditioned(tags: list[str], cond: ConditionFilter) -> bool:
    """Drop only when content is excluded and nothing in the tag set is selected.

    Madbuild HTML5 keeps unselected-but-not-excluded tags (e.g. DocCond.admin)
    as ``data-mc-conditions`` for runtime evaluation. Selected tags are also
    kept with ``data-mc-conditions``. Only hard excludes (with no selected OR
    sibling) are removed at build time.
    """
    if not tags:
        return False
    if cond.allows(tags):
        return False
    return any(t in cond.exclude for t in tags)


def _remove_excluded_elements(text: str, cond: ConditionFilter) -> str:
    """Remove elements bearing MadCap:conditions that the filter rejects."""
    # Iterate because removals shift indices; scan repeatedly until stable.
    for _ in range(200):
        match = _CONDITIONS_ON_TAG_RE.search(text)
        if not match:
            break
        tags = parse_conditions_attr(match.group(1))
        # Find the start of the element containing this attribute
        el_start = text.rfind("<", 0, match.start())
        if el_start < 0:
            # orphan attribute — strip it
            text = text[: match.start()] + text[match.end() :]
            continue
        # Leave MadCap:conditionalText for _expand_conditional_text; convert
        # MadCap:conditions → data-mc-conditions so the scan advances.
        open_chunk = text[el_start : match.start() + 40]
        if re.match(r"<MadCap:conditionalText\b", open_chunk, re.IGNORECASE):
            text = _replace_conditions_attr(text, match)
            continue
        if not _should_drop_conditioned(tags, cond):
            # Keep element; convert MadCap:conditions → data-mc-conditions
            text = _replace_conditions_attr(text, match)
            continue
        el_end = _element_end(text, el_start)
        if el_end < 0:
            text = text[: match.start()] + text[match.end() :]
            continue
        # Drop the whole line when the element was the only content on it.
        # Mid-sentence peers (e.g. "see <xref…><conditionalText…>") must keep
        # the preceding space that belongs to surrounding prose.
        drop_start = el_start
        while drop_start > 0 and text[drop_start - 1] in " \t":
            drop_start -= 1
        if drop_start > 0 and text[drop_start - 1] == "\n":
            drop_start -= 1
        else:
            drop_start = el_start
        text = text[:drop_start] + text[el_end:]
    return _prune_empty_list_shells(text)


def _prune_empty_list_shells(text: str) -> str:
    """Remove empty ``<li>`` / ``<ol>`` / ``<ul>`` left after dropping content."""
    empty_re = re.compile(r"<(li|ol|ul)\b[^>]*>\s*</\1\s*>", re.IGNORECASE)
    for _ in range(50):
        match = empty_re.search(text)
        if not match:
            break
        drop_start = match.start()
        while drop_start > 0 and text[drop_start - 1] in " \t":
            drop_start -= 1
        if drop_start > 0 and text[drop_start - 1] == "\n":
            drop_start -= 1
        text = text[:drop_start] + text[match.end() :]
    return text


def _element_end(text: str, el_start: int) -> int:
    """Return index just past the element starting at el_start, or -1."""
    gt = text.find(">", el_start)
    if gt < 0:
        return -1
    # Self-closing
    if text[el_start:gt + 1].rstrip().endswith("/>") or text[gt - 1] == "/":
        return gt + 1
    # Parse tag name
    m = re.match(r"<(/)?([A-Za-z][\w:.-]*)", text[el_start:])
    if not m or m.group(1):
        return -1
    tag = m.group(2)
    # Void-ish HTML tags without close
    if tag.lower() in {"br", "img", "hr", "meta", "link", "input"}:
        return gt + 1
    depth = 1
    pos = gt + 1
    open_re = re.compile(rf"<{re.escape(tag)}\b", re.IGNORECASE)
    close_re = re.compile(rf"</{re.escape(tag)}\s*>", re.IGNORECASE)
    while depth > 0 and pos < len(text):
        next_open = open_re.search(text, pos)
        next_close = close_re.search(text, pos)
        if next_close is None:
            return -1
        if next_open and next_open.start() < next_close.start():
            # Could be self-closing open
            end_gt = text.find(">", next_open.start())
            chunk = text[next_open.start() : end_gt + 1]
            if "/>" in chunk:
                pos = end_gt + 1
            else:
                depth += 1
                pos = end_gt + 1
        else:
            depth -= 1
            pos = next_close.end()
    return pos


def _expand_variables(
    text: str,
    variables: VariableStore,
    cond: ConditionFilter | None = None,
) -> str:
    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        raw_cond = _raw_conditions(attrs)
        tags = parse_conditions_attr(raw_cond)
        if cond is not None and tags and _should_drop_conditioned(tags, cond):
            return ""
        name = attrs.get("name") or attrs.get("MadCap:name") or ""
        value = variables.get(name)
        # MadCap:variable spans use plain text; HTML-valued variables (e.g.
        # mybalabit with an <a> child) contribute only their text content.
        plain = re.sub(r"<[^>]+>", "", value)
        cond_html = f' data-mc-conditions="{raw_cond}"' if raw_cond else ""
        return f'<span class="mc-variable {name} variable"{cond_html}>{plain}</span>'

    return _VAR_RE.sub(repl, text)


def _expand_xrefs(
    text: str,
    project_root: Path,
    topic_path: Path,
    variables: VariableStore,
    *,
    built_topics: frozenset[Path] | None = None,
) -> str:
    # Innermost first so nested <MadCap:xref> wrappers don't leave residue.
    xref_inner = re.compile(
        r"<MadCap:xref\b([^>]*)>((?:(?!<MadCap:xref\b).)*?)</MadCap:xref>",
        re.IGNORECASE | re.DOTALL,
    )

    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        href = attrs.get("href") or attrs.get("MadCap:href") or "#"
        inner = match.group(2)

        # Madbuild drops the <a> when the xref target is not in this HTML5
        # output, leaving the inner format-colored span (source color intact).
        if not _xref_target_in_output(project_root, topic_path, href, built_topics):
            return _xref_inner_html(inner, variables, normalize_color=False)

        # Prefer target topic title ({paratext}) when available
        paratext = _xref_paratext(project_root, topic_path, href, variables)
        if paratext:
            inner_html = (
                f'<span style="color: #016b91;" class="mcFormatColor">{paratext}</span>'
            )
        else:
            inner_html = _xref_inner_html(inner, variables, normalize_color=True)
        xref_format = attrs.get("xrefformat") or _DEFAULT_XREF_FORMAT
        href_out, selected = _xref_href_for_output(project_root, topic_path, href)
        selected_cls = " selected" if selected else ""
        cond_val = _raw_conditions(attrs)
        cond_html = f' data-mc-conditions="{cond_val}"' if cond_val else ""
        return (
            f'<a href="{href_out}" class="MCXref xref{selected_cls}" '
            f'xrefformat="{xref_format}"{cond_html}>'
            f"{inner_html}</a>"
        )

    for _ in range(12):
        nxt = xref_inner.sub(repl, text)
        if nxt == text:
            break
        text = nxt
    # Drop any residual closing tags from malformed nesting
    text = re.sub(r"</MadCap:xref>", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"(<p\b[^>]*>)\s+(<a\b[^>]*class=\"MCXref xref\"[^>]*>)",
        r"\1\2",
        text,
        flags=re.IGNORECASE,
    )
    return text


def _xref_inner_html(
    inner: str,
    variables: VariableStore,
    *,
    normalize_color: bool,
) -> str:
    """Resolve variables inside xref children; optionally force xref blue."""
    inner = _VAR_RE.sub(
        lambda m: variables.get(
            _attrs(m.group(1)).get("name")
            or _attrs(m.group(1)).get("MadCap:name")
            or ""
        ),
        inner,
    )
    inner = variables.resolve_text(inner)
    if normalize_color:
        inner = re.sub(
            r'style="color:\s*#[0-9a-fA-F]+;"',
            'style="color: #016b91;"',
            inner,
        )
    return inner.strip()


def _xref_target_in_output(
    project_root: Path,
    topic_path: Path,
    href: str,
    built_topics: frozenset[Path] | None,
) -> bool:
    """True if the xref should remain an ``<a>`` for this HTML5 target."""
    if built_topics is None:
        return True
    target_ref, _, _ = href.partition("#")
    if not target_ref:
        return True
    target = target_ref.replace("\\", "/")
    if target.startswith(("http://", "https://", "mailto:")):
        return True
    resolved = _resolve_xref_topic_path(project_root, topic_path, target)
    if resolved is None:
        return False
    return resolved in built_topics


def _resolve_xref_topic_path(
    project_root: Path,
    topic_path: Path,
    target: str,
) -> Path | None:
    """Resolve an xref file path (no fragment) to an absolute Path."""
    try:
        if target.startswith("/"):
            return project_path(project_root, target)
        return (topic_path.parent / target).resolve()
    except OSError:
        return None


def _xref_href_for_output(
    project_root: Path,
    topic_path: Path,
    href: str,
) -> tuple[str, bool]:
    """Return (href, is_self_reference).

    Madbuild rewrites same-topic file hrefs to ``href="#"`` and adds the
    ``selected`` class. A source ``href="#"`` stays without ``selected``.
    """
    target_ref, _, anchor = href.partition("#")
    if not target_ref:
        return (href if href else "#", False)
    target = target_ref.replace("\\", "/")
    resolved = _resolve_xref_topic_path(project_root, topic_path, target)
    if resolved is None:
        return (href, False)
    try:
        if resolved == topic_path.resolve():
            return ("#" if not anchor else f"#{anchor}", True)
    except OSError:
        pass
    return (href, False)


def _xref_paratext(
    project_root: Path,
    topic_path: Path,
    href: str,
    variables: VariableStore,
) -> str:
    target_ref, _, anchor = href.partition("#")
    if target_ref:
        path = _resolve_xref_topic_path(
            project_root, topic_path, target_ref.replace("\\", "/")
        )
    else:
        path = topic_path
    if path is None or not path.is_file():
        return ""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return ""

    def clean_heading(html: str) -> str:
        title = _VAR_RE.sub(
            lambda mm: variables.get(
                _attrs(mm.group(1)).get("name")
                or _attrs(mm.group(1)).get("MadCap:name")
                or ""
            ),
            html,
        )
        title = variables.resolve_text(title)
        title = re.sub(r"<[^>]+>", "", title)
        # Drop markup indent before </h1>; keep a same-line trailing space
        # that madbuild includes in {paratext} link text.
        title = re.sub(r"\n[ \t]*$", "", title)
        # Keep leading pretty-print whitespace (e.g. caption text after
        # <a name>); only collapse whitespace in the visible text run.
        m = re.match(r"^(\s*)(.*)\Z", title, re.DOTALL)
        leading, rest = m.group(1), m.group(2)
        rest = re.sub(r"\s+", " ", rest)
        return leading + rest

    if anchor:
        m = re.search(
            rf'<(h[1-6])\b[^>]*\b(?:name|id)="{re.escape(anchor)}"[^>]*>(.*?)</\1>',
            raw,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            return clean_heading(m.group(2))
        # Bookmarks inside captions/paragraphs: <a name="..."></a> TITLE </caption>
        # Include whitespace after </a> in the capture — madbuild keeps it in
        # {paratext} (leading newline + tabs become a Markdown soft break).
        m = re.search(
            rf'<a\b[^>]*\bname="{re.escape(anchor)}"[^>]*>\s*</a>(.*?)</',
            raw,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            return clean_heading(m.group(1))
        m = re.search(
            rf'<a\b[^>]*\bid="{re.escape(anchor)}"[^>]*>\s*</a>(.*?)</',
            raw,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            return clean_heading(m.group(1))

    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", raw, re.IGNORECASE | re.DOTALL)
    if not m:
        return ""
    return clean_heading(m.group(1))


def _apply_autonumbers(text: str, counters: dict[str, int]) -> str:
    """Renumber MadCap:autonum globally (Figure/Table series).

    Also apply Table N prefixes to bare ``<caption>`` elements that madbuild
    autonumbers from stylesheet rules.
    """

    pattern = re.compile(
        r'\s+MadCap:autonum="([^"]*)"(\s*)(/?)>',
        re.IGNORECASE,
    )

    def renumber_label(original: str) -> tuple[str, bool]:
        # Only Figure/Table series are globally renumbered; Appendix and other
        # prefixes keep the stylesheet label as-is (madbuild uses Transparent).
        m = re.match(r"(Figure|Table)\s*\d*\s*:\s*", original, re.IGNORECASE)
        if not m:
            return original, False
        kind = m.group(1).title()
        counters[kind] = counters.get(kind, 0) + 1
        return f"{kind} {counters[kind]}: ", True

    def repl_full(match: re.Match[str]) -> str:
        original = match.group(1)
        space = match.group(2)
        self_close = match.group(3)
        label, is_figure_table = renumber_label(original)
        inner_class = "" if is_figure_table else ' class="Transparent"'
        if self_close:
            return f' data-mc-autonum="{label}"{space}/>'
        return (
            f' data-mc-autonum="{label}"{space}>'
            f'<span class="autonumber"><span{inner_class}>{label}</span></span>'
        )

    text = pattern.sub(repl_full, text)

    # Bare captions (no MadCap:autonum) still get Table N like madbuild
    def caption_repl(match: re.Match[str]) -> str:
        open_tag = match.group(1)
        if "data-mc-autonum" in open_tag.lower() or "madcap:autonum" in open_tag.lower():
            return match.group(0)
        inner = match.group(2)
        if not inner.strip():
            return match.group(0)
        counters["Table"] = counters.get("Table", 0) + 1
        label = f"Table {counters['Table']}: "
        return (
            f'{open_tag[:-1]} data-mc-autonum="{label}">'
            f'<span class="autonumber"><span>{label}</span></span>'
            f"{inner}</caption>"
        )

    text = re.sub(
        r"(<caption\b[^>]*>)(.*?)</caption>",
        caption_repl,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return text


def _expand_code_snippets(text: str) -> str:
    """Convert MadCap:codeSnippet blocks to madbuild codeSnippet divs."""
    pattern = re.compile(
        r"<MadCap:codeSnippet\b[^>]*>\s*"
        r"(?:<MadCap:codeSnippetCopyButton\s*/?\s*>\s*)?"
        r"(?:</MadCap:codeSnippetCopyButton>\s*)?"
        r"(?:<MadCap:codeSnippetCaption\b[^>]*>(.*?)</MadCap:codeSnippetCaption>\s*)?"
        r"<MadCap:codeSnippetBody\b([^>]*)>(.*?)</MadCap:codeSnippetBody>\s*"
        r"</MadCap:codeSnippet>",
        re.IGNORECASE | re.DOTALL,
    )

    def repl(match: re.Match[str]) -> str:
        caption_inner = match.group(1)
        attrs = _attrs(match.group(2))
        body = match.group(3)
        lang = attrs.get("style") or ""
        lang_m = re.search(r"mc-code-lang:\s*([^;]+)", lang)
        lang_name = (lang_m.group(1).strip() if lang_m else "")
        use_line = attrs.get("MadCap:useLineNumbers") or attrs.get("useLineNumbers") or "False"
        line_start = attrs.get("MadCap:lineNumberStart") or attrs.get("lineNumberStart") or "1"
        continue_ = attrs.get("MadCap:continue") or attrs.get("continue") or "False"
        # Madbuild keeps code on one logical line with <br /> separators and
        # non-breaking spaces for leading indent; highlight is approximate.
        body_html = _format_code_snippet_body(body, lang_name)
        gutter = ""
        if use_line.lower() == "true":
            gutter = _code_snippet_line_numbers_span(body, line_start)
        caption_html = ""
        if caption_inner is not None:
            cap = caption_inner.strip()
            if cap.lower().startswith("<p>") and cap.lower().endswith("</p>"):
                # Keep inner <p> wrapper as a caption div child when present
                caption_html = f'<div class="codeSnippetCaption">\n                    {cap}\n                </div>\n                '
            elif cap:
                caption_html = f'<div class="codeSnippetCaption">{cap}</div>\n                '
        style_attr = f'style="mc-code-lang: {lang_name};" ' if lang_name else ""
        return (
            '<div class="codeSnippet">'
            '<a class="codeSnippetCopyButton" role="button" href="javascript:void(0);">Copy</a>\n'
            f"                {caption_html}"
            f'<div {style_attr}class="codeSnippetBody" '
            f'data-mc-continue="{continue_}" data-mc-line-number-start="{line_start}" '
            f'data-mc-use-line-numbers="{use_line}">'
            f"<pre>{gutter}{body_html}</pre>\n"
            f"                </div>\n"
            f"            </div>"
        )

    return pattern.sub(repl, text)


def _code_snippet_body_lines(body: str) -> list[str]:
    """Normalize snippet body text and split into display lines (no trailing blank)."""
    text = (
        body.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
    )
    lines = text.split("\n")
    # Drop a single trailing empty line often present in snippets
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return lines


def _code_snippet_line_numbers_span(body: str, line_start: str) -> str:
    """Madbuild gutter: ``codeSnippetLineNumbers`` span inside ``<pre>`` before ``<code>``."""
    try:
        start = int(line_start)
    except ValueError:
        start = 1
    n = len(_code_snippet_body_lines(body))
    numbers = "\n".join(str(start + i) for i in range(n))
    # Trailing newline after the last number matches madbuild Output_exact.
    return (
        '<span class="codeSnippetLineNumbers" '
        'style="border-right: #AAA 2px solid;" aria-hidden="true">'
        f"{numbers}\n"
        "</span>"
    )


def _format_code_snippet_body(body: str, lang_name: str) -> str:
    """Format code body toward madbuild (br separators; light highlighting)."""
    # Source body is XML-escaped text; decode newlines then re-escape via spans
    lines = _code_snippet_body_lines(body)
    rendered: list[str] = []
    for line in lines:
        # Expand every tab (width 4) before nbsp conversion. Snippet bodies are
        # later wrapped in <pre>, which _tabs_to_spaces leaves alone.
        line = line.expandtabs(4)
        escaped = html.escape(line, quote=False)
        escaped = _code_spaces_to_nbsp(escaped)
        highlighted = _highlight_code_line(escaped, lang_name)
        rendered.append(highlighted)
    inner = "<br />".join(rendered)
    return f"<code>{inner}</code>"


def _code_spaces_to_nbsp(escaped_line: str) -> str:
    """Match madbuild: padding and trailing spaces become ``&#160;``.

    Single inter-token spaces (``, [Name]``, ``= value``) stay as regular
    spaces; runs of two or more spaces and any trailing spaces are nbsp.
    """
    stripped = escaped_line.rstrip(" ")
    trailing = len(escaped_line) - len(stripped)
    body = re.sub(r" {2,}", lambda m: "&#160;" * len(m.group(0)), stripped)
    return body + ("&#160;" * trailing)


def _highlight_code_line(escaped_line: str, lang_name: str) -> str:
    """Apply lightweight madbuild-like syntax colors to one escaped line."""
    lang = (lang_name or "").lower()
    if not escaped_line:
        return escaped_line
    if lang in {"xml", "html"}:
        # Color tags green-ish like madbuild (#63a35c); attrs purple/orange.
        def tag_repl(m: re.Match[str]) -> str:
            return f'<span style="color: #63a35c; ">{m.group(0)}</span>'

        return re.sub(r"&lt;/?/?[A-Za-z][^&]*?&gt;", tag_repl, escaped_line)
    if lang in {"powershell", "ps", "shell"}:
        # Bold cmdlets / operators roughly like madbuild
        def cmd_repl(m: re.Match[str]) -> str:
            return (
                f'<span style="color: #a71d5d; font-weight: bold; ">'
                f"{m.group(0)}</span>"
            )

        line = re.sub(r"\b[A-Z][A-Za-z]+-[A-Za-z0-9]+\b", cmd_repl, escaped_line)
        line = re.sub(
            r"\$[A-Za-z_][A-Za-z0-9_]*",
            lambda m: f'<span style="font-weight: bold; ">{m.group(0)}</span>',
            line,
        )
        return line
    return escaped_line


def _lowercase_style_urls(text: str) -> str:
    """Lowercase url(...) paths inside style attributes (table styles, etc.)."""

    def repl(match: re.Match[str]) -> str:
        return f"url('{match.group(1).lower()}')"

    return re.sub(r"url\('([^']+)'\)", repl, text)


def _expand_compact_list_items(text: str) -> str:
    """Expand ``<li><p>…</p></li>`` to madbuild's multiline list-item form."""

    pattern = re.compile(r"<li><p>(.*?)</p></li>", re.IGNORECASE | re.DOTALL)

    def repl(match: re.Match[str]) -> str:
        start = match.start()
        line_start = text.rfind("\n", 0, start) + 1
        # Only leading whitespace counts as indent. Compact source often jams
        # ``</p><ul><li><p>…`` on one line; using the whole prefix duplicated it.
        prefix = text[line_start:start]
        indent_m = re.match(r"[ \t]*", prefix)
        indent = indent_m.group(0) if indent_m else ""
        inner = match.group(1)
        return f"<li>\n{indent}    <p>{inner}</p>\n{indent}</li>"

    text = pattern.sub(repl, text)
    # Break jammed block tags that madbuild emits on separate lines.
    text = _break_jammed_tags(text)
    return text


def _break_jammed_tags(text: str) -> str:
    """Insert newlines between jammed block-level tags, preserving line indent."""

    pairs = (
        (r"</p><ul>", "</p>\n{indent}<ul>"),
        (r"</p><ol>", "</p>\n{indent}<ol>"),
        (r"<ul><li>", "<ul>\n{indent}    <li>"),
        (r"<ol><li>", "<ol>\n{indent}    <li>"),
        (r"</li><li>", "</li>\n{indent}<li>"),
        (r"</li></ul>", "</li>\n{indent}</ul>"),
        (r"</li></ol>", "</li>\n{indent}</ol>"),
        (r"</ul></p>", "</ul>\n{indent}</p>"),
        (r"</ol></p>", "</ol>\n{indent}</p>"),
    )
    for _ in range(5):
        changed = False
        for pattern, template in pairs:
            def repl(match: re.Match[str], template: str = template) -> str:
                line_start = text.rfind("\n", 0, match.start()) + 1
                indent_m = re.match(r"[ \t]*", text[line_start : match.start()])
                indent = indent_m.group(0) if indent_m else ""
                return template.format(indent=indent)

            nxt, n = re.subn(pattern, repl, text, flags=re.IGNORECASE)
            if n:
                text = nxt
                changed = True
        if not changed:
            break
    return text


def _number_ordered_lists(text: str) -> str:
    """Add value=\"N\" to direct <li> of each <ol>; honor MadCap:continue."""

    # Global continue counter for MadCap:continue="true" lists
    continue_counter = 0

    def number_direct_lis(inner: str, start_at: int = 0) -> tuple[str, int]:
        """Number top-level <li> only; skip nested lists and orphan nested <li>."""
        counter = start_at
        pos = 0
        out: list[str] = []
        li_depth = 0
        token = re.compile(
            r"(<ul\b[^>]*>)|(<ol\b[^>]*>)|(</li\s*>)|(<li(\s[^>]*)?>)",
            re.IGNORECASE,
        )
        while True:
            m = token.search(inner, pos)
            if not m:
                out.append(inner[pos:])
                break
            out.append(inner[pos : m.start()])
            if m.group(1) is not None or m.group(2) is not None:
                el_end = _element_end(inner, m.start())
                if el_end < 0:
                    out.append(m.group(0))
                    pos = m.end()
                else:
                    out.append(inner[m.start() : el_end])
                    pos = el_end
            elif m.group(3) is not None:
                out.append(m.group(0))
                li_depth = max(0, li_depth - 1)
                pos = m.end()
            else:
                attrs = m.group(5) or ""
                if li_depth == 0:
                    counter += 1
                    if re.search(r"\bvalue=", attrs, re.IGNORECASE):
                        vm = re.search(r'\bvalue="(\d+)"', attrs, re.IGNORECASE)
                        if vm:
                            counter = int(vm.group(1))
                        out.append(m.group(0))
                    else:
                        out.append(f'<li value="{counter}"{attrs}>')
                else:
                    # Nested/orphan <li> — leave unnumbered like madbuild
                    out.append(m.group(0))
                li_depth += 1
                pos = m.end()
        return "".join(out), counter

    result: list[str] = []
    pos = 0
    while pos < len(text):
        m = re.search(r"<ol\b[^>]*>", text[pos:], re.IGNORECASE)
        if not m:
            result.append(text[pos:])
            break
        start = pos + m.start()
        result.append(text[pos:start])
        open_end = pos + m.end()
        end = _element_end(text, start)
        if end < 0:
            result.append(text[start:])
            break
        open_tag = text[start:open_end]
        close_match = re.search(r"</ol\s*>\s*$", text[open_end:end], re.IGNORECASE)
        if close_match is None:
            result.append(text[start:end])
            pos = end
            continue
        inner_with_close = text[open_end:end]
        close_start = close_match.start()
        inner = inner_with_close[:close_start]
        close_tag = inner_with_close[close_start:]

        # Nested ols first
        inner = _number_ordered_lists(inner)

        continues = bool(
            re.search(
                r"""(?:MadCap:continue|data-mc-continue)\s*=\s*["']true["']""",
                open_tag,
                re.IGNORECASE,
            )
        )
        # Normalize continue attr to madbuild form
        open_tag = re.sub(
            r"\s*MadCap:continue\s*=\s*\"[^\"]*\"",
            "",
            open_tag,
            flags=re.IGNORECASE,
        )
        open_tag = re.sub(
            r"\s*data-mc-continue\s*=\s*\"[^\"]*\"",
            "",
            open_tag,
            flags=re.IGNORECASE,
        )
        if continues:
            open_tag = open_tag[:-1] + ' data-mc-continue="true">'
            start_at = continue_counter
        else:
            start_at = 0

        inner, last = number_direct_lis(inner, start_at=start_at)
        continue_counter = last
        result.append(f"{open_tag}{inner}{close_tag}")
        pos = end
    return "".join(result)


def _unwrap_nested_note_paragraphs(text: str) -> str:
    """Flatten nested ``<p>`` wrappers madbuild removes."""
    text = re.sub(
        r'(<span class="AllNoteStyles">[^<]*</span>)\s*<p>(.*?)</p>',
        r"\1 \2",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # CAUTION/WARNING labels in yellow note tables
    text = re.sub(
        r'(<span class="Yellow">[^<]*</span>)\s*<p>(.*?)</p>',
        r"\1 \2",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Only unwrap truly nested <p> (do not cross an intervening </p>).
    for _ in range(5):
        nxt = re.sub(
            r"(<p\b[^>]*>)((?:(?!</p>).)*?)<p>(.*?)</p>(\s*)</p>",
            r"\1\2\3\4</p>",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if nxt == text:
            break
        text = nxt
    # Recover opening <p> before <img> when only the closing </p> remains
    text = re.sub(
        r"(<td\b[^>]*>)\s*(<img\b[^>]*>)\s*</p>",
        r"\1<p>\2</p>",
        text,
        flags=re.IGNORECASE,
    )
    return text


def topic_html_conditions(topic_path: Path) -> str:
    """Return comma-separated MadCap:conditions from the topic ``<html>`` tag."""
    try:
        raw = topic_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(
        r"<html\b[^>]*MadCap:conditions=\"([^\"]*)\"",
        raw,
        re.IGNORECASE,
    )
    return m.group(1) if m else ""


def _expand_dropdowns(text: str) -> str:
    """Convert MadCap:dropDown blocks to madbuild MCDropDown markup."""
    pattern = re.compile(
        r"<MadCap:dropDown\b[^>]*>\s*"
        r"<MadCap:dropDownHead\b[^>]*>\s*"
        r"<MadCap:dropDownHotspot\b[^>]*>(.*?)</MadCap:dropDownHotspot>\s*"
        r"</MadCap:dropDownHead>\s*"
        r"<MadCap:dropDownBody\b[^>]*>(.*?)</MadCap:dropDownBody>\s*"
        r"</MadCap:dropDown>",
        re.IGNORECASE | re.DOTALL,
    )

    def repl(match: re.Match[str]) -> str:
        hotspot = match.group(1).strip()
        body = match.group(2)
        # Preserve body indent relative to surrounding text
        return (
            '<div class="MCDropDown MCDropDown_Closed dropDown">'
            '<span class="MCDropDownHead dropDownHead">'
            '<a href="#" class="MCDropDownHotSpot dropDownHotspot MCDropDownHotSpot_ '
            'MCHotSpotImage" aria-expanded="false">'
            '<img class="MCDropDown_Image_Icon" '
            'src="../../Skins/Default/Stylesheets/Images/transparent.gif" '
            'height="11" width="16" alt="Closed" data-mc-alt2="Open" />'
            f"{hotspot}</a></span>\n"
            f'                            <div class="MCDropDownBody dropDownBody">'
            f"{body}"
            f"</div>\n"
            f"                        </div>"
        )

    return pattern.sub(repl, text)


def _tabs_to_spaces(text: str) -> str:
    """Expand tabs to 4 spaces outside ``<pre>`` (madbuild leaves raw pre tabs).

    Code-snippet bodies already expand tabs (and convert padding to ``&#160;``)
    before this runs; applying expandtabs inside ordinary ``<pre>`` would turn
    literal tabs into spaces and diverge from madbuild.
    """
    parts = re.split(r"(<pre\b[^>]*>.*?</pre>)", text, flags=re.IGNORECASE | re.DOTALL)
    out: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
        else:
            out.append(part.expandtabs(4))
    return "".join(out)


def _lowercase_local_asset_paths(text: str) -> str:
    """Lowercase relative image/src paths (MakeFileLowerCase).

    Skin chrome paths keep their original casing (``Skins/Default/...``).
    """

    def repl(match: re.Match[str]) -> str:
        src = match.group(1)
        if src.startswith(("http://", "https://", "data:", "mailto:", "#")):
            return match.group(0)
        path_part, sep, anchor = src.partition("#")
        norm = path_part.replace("\\", "/")
        if re.search(r"(?:^|/)Skins/", norm):
            return match.group(0)
        return f'src="{path_part.lower()}{sep}{anchor}"'

    return _IMG_SRC_RE.sub(repl, text)


def _expand_conditional_text(text: str, cond: ConditionFilter) -> str:
    """Handle MadCap:conditionalText like madbuild HTML5.

    Same keep/drop rule as element-level ``MadCap:conditions``: drop when the
    tag set is excluded and nothing in it is selected; keep selected tags and
    unselected-but-not-excluded tags with ``data-mc-conditions`` for runtime.
    """

    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        raw_cond = _raw_conditions(attrs)
        tags = parse_conditions_attr(raw_cond)
        inner = match.group(2)
        if not tags:
            return inner
        if _should_drop_conditioned(tags, cond):
            return ""
        cond_attr = raw_cond or ",".join(tags)
        return (
            f'<MadCap:conditionalText data-mc-conditions="{cond_attr}">'
            f"{inner}</MadCap:conditionalText>"
        )

    # Repeat for nesting
    for _ in range(10):
        nxt = _COND_TEXT_RE.sub(repl, text)
        if nxt == text:
            break
        text = nxt
    # Collapse whitespace left by removed conditional branches (e.g. a dropped
    # branch leaving ``\n    ,``). Never touch codeSnippetBody — SQL and similar
    # sources use leading commas on new lines for alignment.
    text = _collapse_conditional_comma_whitespace(text)
    return text


def _collapse_conditional_comma_whitespace(text: str) -> str:
    """Join ``\\n`` + indent + ``,`` outside MadCap code snippet bodies."""
    parts = re.split(
        r"(<MadCap:codeSnippetBody\b[^>]*>.*?</MadCap:codeSnippetBody>)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    out: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
        else:
            out.append(re.sub(r"[ \t]*\n[ \t]+,", ",", part))
    return "".join(out)


def _strip_madcap_attrs(text: str) -> str:
    text = _ANY_MADCAP_ATTR_RE.sub("", text)
    # Drop leftover MadCap elements that are proxies / unsupported
    text = re.sub(
        r"<MadCap:(?:tocProxy|glossaryProxy|indexProxy|bodyProxy|"
        r"breadcrumbsProxy|topicToolbarProxy|miniTocProxy|"
        r"conceptLink|keywordLink|relatedTopics)[^>]*/?>",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return text
