"""Emit madbuild-shaped topic body HTML via text-preserving transforms.

Madbuild keeps source whitespace and replaces MadCap markers in place. DOM
round-trips (lxml tostring) add xmlns noise and destroy indentation, so HTML5
topic bodies are produced from the source text instead.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from flare_builder.conditions import ConditionFilter, parse_conditions_attr
from flare_builder.project import project_path
from flare_builder.snippets import _resolve_snippet
from flare_builder.variables import VariableStore

logger = logging.getLogger(__name__)

_BODY_RE = re.compile(r"<body\b[^>]*>(.*)</body>", re.IGNORECASE | re.DOTALL)
_SNIPPET_RE = re.compile(
    r"<MadCap:(snippetBlock|snippetText)\b([^>]*)\s*(?:/>|></MadCap:\1>)",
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
) -> str | None:
    """Return indented body inner HTML matching madbuild, or None if excluded.

    ``autonum_counters`` is shared across topics (TOC order) so Figure/Table
    numbers stay globally sequential like madbuild.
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

    text = raw
    for _ in range(12):
        nxt = _expand_snippets_once(text, project_root, topic_path)
        if nxt == text:
            break
        text = nxt

    text = _remove_excluded_elements(text, cond)
    # Xrefs before variable spans so link text gets plain resolved values
    text = _expand_xrefs(text, project_root, topic_path, variables)
    text = _expand_conditional_text(text, cond)
    text = _expand_variables(text, variables, cond)
    text = _expand_code_snippets(text)
    text = _apply_autonumbers(text, counters)
    text = _number_ordered_lists(text)
    text = _expand_compact_list_items(text)
    text = _unwrap_nested_note_paragraphs(text)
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
    # Nest under #mc-main-content (+4 spaces, matching madbuild)
    indented = "\n".join(("    " + line if line.strip() else line) for line in lines)
    return indented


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


def _expand_snippets_once(
    text: str,
    project_root: Path,
    topic_path: Path,
) -> str:
    def repl(match: re.Match[str]) -> str:
        kind = match.group(1)
        attrs = _attrs(match.group(2))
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
        body_inner = body_m.group(1)
        # Determine indent of the snippet tag line
        start = match.start()
        line_start = text.rfind("\n", 0, start) + 1
        tag_indent = text[line_start:start]
        if kind.lower() == "snippettext":
            # Inline: collapse to text/markup without surrounding newlines
            collapsed = body_inner.strip()
            # If purely wrapping a single text-ish chunk, keep inner content
            return collapsed
        return _reindent_fragment(body_inner, tag_indent)

    return _SNIPPET_RE.sub(repl, text)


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


def _remove_excluded_elements(text: str, cond: ConditionFilter) -> str:
    """Remove elements bearing MadCap:conditions that the filter rejects."""
    # Iterate because removals shift indices; scan repeatedly until stable.
    for _ in range(50):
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
        if cond.allows(tags):
            # Keep element; strip only this attribute occurrence
            text = text[: match.start()] + text[match.end() :]
            continue
        el_end = _element_end(text, el_start)
        if el_end < 0:
            text = text[: match.start()] + text[match.end() :]
            continue
        # Drop the whole line when the element was the only content on it
        drop_start = el_start
        while drop_start > 0 and text[drop_start - 1] in " \t":
            drop_start -= 1
        if drop_start > 0 and text[drop_start - 1] == "\n":
            drop_start -= 1
        text = text[:drop_start] + text[el_end:]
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
        tags = parse_conditions_attr(
            attrs.get("MadCap:conditions") or attrs.get("conditions")
        )
        if cond is not None and tags and not cond.allows(tags):
            return ""
        name = attrs.get("name") or attrs.get("MadCap:name") or ""
        value = variables.get(name)
        return f'<span class="mc-variable {name} variable">{value}</span>'

    return _VAR_RE.sub(repl, text)


def _expand_xrefs(
    text: str,
    project_root: Path,
    topic_path: Path,
    variables: VariableStore,
) -> str:
    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        href = attrs.get("href") or attrs.get("MadCap:href") or "#"
        inner = match.group(2)
        # Prefer target topic title ({paratext}) when available
        paratext = _xref_paratext(project_root, topic_path, href, variables)
        if paratext:
            inner_html = (
                f'<span style="color: #016b91;" class="mcFormatColor">{paratext}</span>'
            )
        else:
            inner = _VAR_RE.sub(
                lambda m: variables.get(
                    _attrs(m.group(1)).get("name")
                    or _attrs(m.group(1)).get("MadCap:name")
                    or ""
                ),
                inner,
            )
            inner = variables.resolve_text(inner)
            # Normalize format color to madbuild default
            inner = re.sub(
                r'style="color:\s*#[0-9a-fA-F]+;"',
                'style="color: #016b91;"',
                inner,
            )
            inner_html = inner.strip()
        xref_format = attrs.get("xrefformat") or _DEFAULT_XREF_FORMAT
        return (
            f'<a href="{href}" class="MCXref xref" xrefformat="{xref_format}">'
            f"{inner_html}</a>"
        )

    text = _XREF_RE.sub(repl, text)
    text = re.sub(
        r"(<p\b[^>]*>)\s+(<a\b[^>]*class=\"MCXref xref\"[^>]*>)",
        r"\1\2",
        text,
        flags=re.IGNORECASE,
    )
    return text


def _xref_paratext(
    project_root: Path,
    topic_path: Path,
    href: str,
    variables: VariableStore,
) -> str:
    target_ref, _, anchor = href.partition("#")
    path: Path | None
    if target_ref:
        target = target_ref.replace("\\", "/")
        if target.startswith("/"):
            path = project_path(project_root, target)
        else:
            path = (topic_path.parent / target).resolve()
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
        return re.sub(r"\s+", " ", title).strip()

    if anchor:
        m = re.search(
            rf'<(h[1-6])\b[^>]*\b(?:name|id)="{re.escape(anchor)}"[^>]*>(.*?)</\1>',
            raw,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            return clean_heading(m.group(2))
        # Bookmarks inside captions/paragraphs: <a name="..."></a> TITLE </caption>
        m = re.search(
            rf'<a\b[^>]*\bname="{re.escape(anchor)}"[^>]*>\s*</a>\s*(.*?)</',
            raw,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            return clean_heading(m.group(1))
        m = re.search(
            rf'<a\b[^>]*\bid="{re.escape(anchor)}"[^>]*>\s*</a>\s*(.*?)</',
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
    """Renumber MadCap:autonum globally (Figure/Table series)."""

    pattern = re.compile(
        r'\s+MadCap:autonum="([^"]*)"(\s*)(/?)>',
        re.IGNORECASE,
    )

    def series_for(label: str) -> tuple[str, str]:
        # "Figure 1: " / "Table 3: " → ("Figure", "Figure N: ")
        m = re.match(r"(Figure|Table)\s*\d*\s*:\s*", label, re.IGNORECASE)
        if m:
            kind = m.group(1).title()
            return kind, f"{kind} {{n}}: "
        # Fallback: keep label but still count under generic key
        return label.strip() or "Figure", label

    def repl_full(match: re.Match[str]) -> str:
        original = match.group(1)
        space = match.group(2)
        self_close = match.group(3)
        kind, _fmt = series_for(original)
        counters[kind] = counters.get(kind, 0) + 1
        label = f"{kind} {counters[kind]}: "
        if self_close:
            return f' data-mc-autonum="{label}"{space}/>'
        return (
            f' data-mc-autonum="{label}"{space}>'
            f'<span class="autonumber"><span>{label}</span></span>'
        )

    return pattern.sub(repl_full, text)


def _expand_code_snippets(text: str) -> str:
    """Convert MadCap:codeSnippet blocks to madbuild codeSnippet divs (simplified)."""
    pattern = re.compile(
        r"<MadCap:codeSnippet\b[^>]*>\s*"
        r"(?:<MadCap:codeSnippetCopyButton\s*/>\s*)?"
        r"<MadCap:codeSnippetBody\b([^>]*)>(.*?)</MadCap:codeSnippetBody>\s*"
        r"</MadCap:codeSnippet>",
        re.IGNORECASE | re.DOTALL,
    )

    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        body = match.group(2)
        lang = attrs.get("style") or ""
        lang_m = re.search(r"mc-code-lang:\s*([^;]+)", lang)
        lang_name = (lang_m.group(1).strip() if lang_m else "")
        # body is already XML-escaped text in source; keep as pre/code content
        # Decode for display then re-escape minimally via keeping source escapes
        return (
            '<div class="codeSnippet">'
            '<a class="codeSnippetCopyButton" role="button" href="javascript:void(0);">Copy</a>\n'
            f'                <div style="mc-code-lang: {lang_name};" class="codeSnippetBody" '
            f'data-mc-continue="False" data-mc-line-number-start="1" '
            f'data-mc-use-line-numbers="False">'
            f"<pre><code>{body}</code></pre>\n"
            f"                </div>\n"
            f"            </div>"
        )

    return pattern.sub(repl, text)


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
        indent = text[line_start:start]
        inner = match.group(1)
        return f"<li>\n{indent}    <p>{inner}</p>\n{indent}</li>"

    return pattern.sub(repl, text)


def _number_ordered_lists(text: str) -> str:
    """Add value=\"N\" to direct <li> children of <ol> only (not nested <ul>)."""

    def repl_ol(match: re.Match[str]) -> str:
        open_tag = match.group(1)
        inner = match.group(2)
        close = match.group(3)
        counter = 0
        pos = 0
        out: list[str] = []
        # Walk inner; skip contents of nested lists when numbering
        pattern = re.compile(
            r"(<ul\b[^>]*>.*?</ul>)|(<ol\b[^>]*>.*?</ol>)|(<li(\s[^>]*)?>)",
            re.IGNORECASE | re.DOTALL,
        )
        for m in pattern.finditer(inner):
            out.append(inner[pos : m.start()])
            if m.group(1) is not None or m.group(2) is not None:
                # nested list — copy through unchanged
                out.append(m.group(0))
            else:
                counter += 1
                attrs = m.group(4) or ""
                if re.search(r"\bvalue=", attrs, re.IGNORECASE):
                    out.append(m.group(0))
                else:
                    out.append(f'<li value="{counter}"{attrs}>')
            pos = m.end()
        out.append(inner[pos:])
        return f"{open_tag}{''.join(out)}{close}"

    return re.sub(
        r"(<ol\b[^>]*>)(.*?)(</ol>)",
        repl_ol,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _unwrap_nested_note_paragraphs(text: str) -> str:
    """Flatten nested ``<p>`` wrappers madbuild removes."""
    text = re.sub(
        r'(<span class="AllNoteStyles">[^<]*</span>)\s*<p>(.*?)</p>',
        r"\1 \2",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for _ in range(5):
        nxt = re.sub(
            r"(<p\b[^>]*>)(.*?)<p>(.*?)</p>(\s*)</p>",
            r"\1\2\3\4</p>",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if nxt == text:
            break
        text = nxt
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


def _tabs_to_spaces(text: str) -> str:
    """Expand tabs to 4 spaces in body content (madbuild normalizes snippet tabs)."""
    # Only transform outside of <style> / <script> — body emit has none of those
    return text.expandtabs(4)


def _lowercase_local_asset_paths(text: str) -> str:
    """Lowercase relative image/src paths (MakeFileLowerCase)."""

    def repl(match: re.Match[str]) -> str:
        src = match.group(1)
        if src.startswith(("http://", "https://", "data:", "mailto:", "#")):
            return match.group(0)
        # Lowercase the path but keep the URL intact otherwise
        path_part, sep, anchor = src.partition("#")
        return f'src="{path_part.lower()}{sep}{anchor}"'

    return _IMG_SRC_RE.sub(repl, text)


def _expand_conditional_text(text: str, cond: ConditionFilter) -> str:
    def repl(match: re.Match[str]) -> str:
        attrs = _attrs(match.group(1))
        tags = parse_conditions_attr(
            attrs.get("MadCap:conditions") or attrs.get("conditions")
        )
        if tags and not cond.allows(tags):
            return ""
        return match.group(2)

    # Repeat for nesting
    for _ in range(10):
        nxt = _COND_TEXT_RE.sub(repl, text)
        if nxt == text:
            break
        text = nxt
    # Collapse whitespace left by removed conditional branches
    text = re.sub(r"[ \t]*\n[ \t]+,", ",", text)
    return text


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
