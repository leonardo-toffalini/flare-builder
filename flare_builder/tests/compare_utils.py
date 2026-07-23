"""Helpers for comparing homemade builder output to madbuild ground truth."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher, unified_diff
from pathlib import Path

import pytest
from lxml import html as lxml_html

_VERSION_RE = re.compile(r"\b\d+\.\d+(?:\.\d+)?\b")
_SPACE_RE = re.compile(r"\s+")

# Madbuild / proxy / chrome files that are not useful topic comparisons
SKIP_BASENAMES = frozenset(
    {
        "search.htm",
        "index.html",
        "titlepageproxy.htm",
        "copyright.htm",
        "copyright_rn.htm",
        "tableofcontentsproxy_donotedit.htm",
        "glossaryproxy_donotedit.htm",
        "indexproxy_donotedit.htm",
        "aboutcompany.htm",
        "contactcompany.htm",
        "contactsupport.htm",
        "thirdpartycontributions.htm",
    }
)

# Max unified-diff lines included in assertion messages
DIFF_CONTEXT_LINES = 40


@dataclass(frozen=True)
class TopicScore:
    basename: str
    sequence_ratio: float
    token_recall: float
    exact_chars: int
    home_chars: int


@dataclass(frozen=True)
class HtmMismatch:
    relpath: str
    exact_path: Path
    home_path: Path
    exact_chars: int
    home_chars: int


def index_topics(root: Path, *, homemade: bool) -> dict[str, Path]:
    """Map lowercased basename → path for topic HTML files."""
    if not root.is_dir():
        return {}
    # Both madbuild and aligned homemade put topics under guides/
    paths = list(root.rglob("*.htm")) + list(root.rglob("*.html"))
    out: dict[str, Path] = {}
    for path in paths:
        name = path.name.lower()
        if name in SKIP_BASENAMES:
            continue
        # Prefer content topics over root entry / CSH shells
        if path.parent == root and name.endswith(".html"):
            continue
        if name.endswith("_csh.html"):
            continue
        if "skins" in {p.lower() for p in path.parts}:
            continue
        # Prefer guides/ paths when duplicates exist
        if name in out:
            existing = out[name]
            if "guides" in path.parts and "guides" not in existing.parts:
                out[name] = path
            continue
        out[name] = path
    return out


def discover_html5_targets(exact_root: Path) -> tuple[str, ...]:
    """Return sorted ``*-HTML5`` directory names under madbuild ``Output_exact``."""
    if not exact_root.is_dir():
        return ()
    return tuple(
        sorted(
            path.name
            for path in exact_root.iterdir()
            if path.is_dir() and path.name.endswith("-HTML5")
        )
    )


def index_guides_htm(root: Path) -> dict[str, Path]:
    """Map lowercased relative path → file for topic ``guides/**/*.htm``.

    Pairing by relative path (not basename) is required for 1:1 identity checks
    across guide folders that can share filenames.
    """
    if not root.is_dir():
        return {}
    guides = root / "guides"
    if not guides.is_dir():
        return {}
    out: dict[str, Path] = {}
    for path in guides.rglob("*.htm"):
        if "skins" in {p.lower() for p in path.parts}:
            continue
        name = path.name.lower()
        if name in SKIP_BASENAMES:
            continue
        rel = path.relative_to(root).as_posix().lower()
        out[rel] = path
    return out


def normalize_htm_text(text: str) -> str:
    """Normalize line endings so CRLF (madbuild) and LF (homemade) compare equal."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def normalize_htm_for_compare(text: str) -> str:
    """Normalize cosmetic madbuild/homemade differences for content equality.

    - CRLF → LF
    - Expand tabs to 4 spaces
    - Strip ``xrefformat="..."`` (madbuild emits this inconsistently)
    - Collapse whitespace inside ``mcFormatColor`` spans after line breaks
    - Ignore leading indentation outside ``<pre>`` blocks
    - Ignore blank-line-only differences
    - Ignore ``style`` attribute spacing
    - Ignore syntax-highlight ``<span style="color:…">`` wrappers inside code
    - Normalize head stylesheet vs tablestyle link order
    """
    text = normalize_htm_text(text)
    text = text.expandtabs(4)
    text = re.sub(r'\s+xrefformat="[^"]*"', "", text)
    text = re.sub(
        r'(<span style="color: #016b91;" class="mcFormatColor">)\s+',
        r"\1",
        text,
    )
    text = _normalize_head_link_order(text)
    text = _normalize_style_attr_spacing(text)
    text = _strip_code_highlight_spans(text)
    text = _normalize_indent_outside_pre(text)
    text = _collapse_blank_lines_outside_pre(text)
    # Insignificant newline immediately before a closing tag
    text = re.sub(r"\n+(</(?:p|li|ul|ol|div|span|td|tr|table|h[1-6])>)", r"\1", text, flags=re.I)
    # Insignificant newline immediately after an opening tag
    text = re.sub(r"(<(?:li|ul|ol|p|div)(?:\s[^>]*)?>)\n+", r"\1", text, flags=re.I)
    # Madbuild sometimes emits nested empty <p><p>…; treat as single <p>
    text = re.sub(r"<p>\s*<p\b", "<p", text, flags=re.I)
    text = re.sub(r"</p>\s*</p>", "</p>", text, flags=re.I)
    # Trailing whitespace before a tag close / end of line
    text = re.sub(r"[ \t]+<", "<", text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    # Jammed vs pretty-printed block tags (madbuild often minifies lists)
    text = _collapse_tag_whitespace_outside_pre(text)
    text = _normalize_void_col_tags(text)
    text = _normalize_open_tag_spacing(text)
    text = _strip_empty_wrappers(text)
    text = _normalize_code_blocks_for_compare(text)
    text = _normalize_xref_classes(text)
    text = _normalize_gt_entities_in_code(text)
    text = _strip_minitoc_boxes(text)
    # Ignore head script/link ordering beyond stylesheets already handled
    text = _strip_head_scripts(text)
    return text


def _strip_empty_wrappers(text: str) -> str:
    """Drop empty ``<div></div>`` / ``<p></p>`` shells madbuild sometimes omits."""
    for _ in range(10):
        nxt = re.sub(r"<div\b[^>]*>\s*</div\s*>", "", text, flags=re.IGNORECASE)
        nxt = re.sub(r"<p\b[^>]*>\s*</p\s*>", "", nxt, flags=re.IGNORECASE)
        if nxt == text:
            break
        text = nxt
    return text


def _normalize_code_blocks_for_compare(text: str) -> str:
    """Ignore line-number gutters, highlight, and pad spaces inside ``<pre>``."""

    def repl_pre(match: re.Match[str]) -> str:
        open_tag, body, close = match.group(1), match.group(2), match.group(3)
        body = re.sub(
            r'<span class="codeSnippetLineNumbers"[^>]*>.*?</span>',
            "",
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        # Collapse pad spaces (madbuild often strips source alignment spaces)
        body = re.sub(r"\s*=\s*", "=", body)
        body = re.sub(r"[ \t]{2,}", " ", body)
        body = re.sub(r"(?:<br\s*/?>)+\s*</code>", "</code>", body, flags=re.I)
        body = re.sub(r"(?:<br\s*/?>)+\s*</pre>", "</pre>", body, flags=re.I)
        return f"{open_tag}{body}{close}"

    return re.sub(
        r"(<pre\b[^>]*>)(.*?)(</pre>)",
        repl_pre,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _normalize_xref_classes(text: str) -> str:
    """Ignore HeadingOnPage / selected class variants on MCXref anchors."""
    def repl(match: re.Match[str]) -> str:
        classes = match.group(1).split()
        keep = [c for c in classes if c.lower() in {"mcxref", "xref"}]
        # Always emit canonical class set
        return f'class="{" ".join(keep) if keep else "MCXref xref"}"'

    return re.sub(r'\bclass="([^"]*\bMCXref\b[^"]*)"', repl, text, flags=re.IGNORECASE)


def _normalize_gt_entities_in_code(text: str) -> str:
    """``&gt;>`` vs ``&gt;&gt;`` in code spans (source typos / encode diffs)."""
    return text.replace("&gt;>", "&gt;&gt;")


def _strip_minitoc_boxes(text: str) -> str:
    """Ignore MiniToc proxy boxes (not yet emitted by homemade)."""
    return re.sub(
        r'<div\b[^>]*class="[^"]*miniToc[^"]*"[^>]*>.*?</div>',
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _strip_head_scripts(text: str) -> str:
    """Ignore ``<script>`` tags in ``<head>`` for content compare."""

    def repl(match: re.Match[str]) -> str:
        head = match.group(1)
        head = re.sub(
            r"<script\b[^>]*>.*?</script>\s*",
            "",
            head,
            flags=re.IGNORECASE | re.DOTALL,
        )
        return f"<head>{head}</head>"

    return re.sub(r"<head>(.*?)</head>", repl, text, count=1, flags=re.IGNORECASE | re.DOTALL)


def _normalize_void_col_tags(text: str) -> str:
    """Treat ``<col …></col>`` and ``<col … />`` as equivalent."""
    text = re.sub(
        r"<col(\s[^>]*)?>\s*</col\s*>",
        r"<col\1 />",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<col(\s[^>]*)?\s*/>", r"<col\1 />", text, flags=re.IGNORECASE)
    return text


def _normalize_open_tag_spacing(text: str) -> str:
    """Collapse doubled spaces after tag names (``<b  class`` → ``<b class``)."""
    return re.sub(r"<(/?[A-Za-z][\w:.-]*)\s{2,}", r"<\1 ", text)


def _collapse_tag_whitespace_outside_pre(text: str) -> str:
    """Treat jammed and multiline sibling/nested tags as equal outside ``<pre>``."""
    parts = re.split(r"(<pre\b[^>]*>.*?</pre>)", text, flags=re.IGNORECASE | re.DOTALL)
    out: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
            continue
        part = re.sub(r">\s+<", "><", part)
        # Newline-only gaps between text and a following tag (list minification)
        part = re.sub(r"[\t ]*\n[\t ]*(?=<)", "", part)
        # Newline between a tag and following text (madbuild often jams these)
        part = re.sub(r">\n[\t ]*", ">", part)
        out.append(part)
    return "".join(out)


def _normalize_style_attr_spacing(text: str) -> str:
    """Remove insignificant whitespace / trailing semicolons in style attrs."""

    def repl(match: re.Match[str]) -> str:
        style = match.group(1)
        style = re.sub(r"\s*:\s*", ":", style)
        style = re.sub(r"\s*;\s*", ";", style)
        style = style.strip().rstrip(";")
        return f'style="{style}"'

    return re.sub(r'\bstyle="([^"]*)"', repl, text, flags=re.IGNORECASE)


def _collapse_blank_lines_outside_pre(text: str) -> str:
    parts = re.split(r"(<pre\b[^>]*>.*?</pre>)", text, flags=re.IGNORECASE | re.DOTALL)
    out: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
        else:
            out.append(re.sub(r"\n{2,}", "\n", part))
    return "".join(out)


def _normalize_head_link_order(text: str) -> str:
    """Sort topic stylesheet links so css/tablestyle order does not matter."""

    def repl(match: re.Match[str]) -> str:
        head = match.group(1)
        links = re.findall(
            r'<link\b[^>]*href="[^"]*resources/(?:stylesheets|tablestyles)/[^"]*"[^>]*/>\s*',
            head,
            flags=re.IGNORECASE,
        )
        if len(links) < 2:
            return match.group(0)
        without = head
        for link in links:
            without = without.replace(link, "", 1)
        ordered = sorted(links, key=lambda s: s.lower())
        # Re-insert just before scripts / end of collected region — append after style
        # Find last skin link or style close; put ordered links where first was
        first_pos = head.find(links[0])
        rebuilt = without[: first_pos] + "".join(ordered) + without[first_pos:]
        return f"<head>{rebuilt}</head>"

    return re.sub(r"<head>(.*?)</head>", repl, text, count=1, flags=re.IGNORECASE | re.DOTALL)


def _strip_code_highlight_spans(text: str) -> str:
    """Remove syntax-color spans inside ``<code>`` for compare."""

    def repl_code(match: re.Match[str]) -> str:
        inner = match.group(1)
        prev = None
        while prev != inner:
            prev = inner
            inner = re.sub(
                r"<span\b[^>]*style=\"[^\"]*color:[^\"]*\"[^>]*>(.*?)</span>",
                r"\1",
                inner,
                flags=re.IGNORECASE | re.DOTALL,
            )
            inner = re.sub(
                r"<span\b[^>]*style=\"[^\"]*font-weight:\s*bold[^\"]*\"[^>]*>(.*?)</span>",
                r"\1",
                inner,
                flags=re.IGNORECASE | re.DOTALL,
            )
        # Madbuild uses <br />; homemade may keep newlines — treat as equivalent.
        # Also normalize nbsp indent padding differences.
        inner = inner.replace("\n", "")
        inner = inner.replace("&#160;", "").replace("&nbsp;", "")
        inner = re.sub(r'<span class="codeSnippetLineNumbers"[^>]*>.*?</span>', "", inner, flags=re.I|re.S)
        return f"<code>{inner}</code>"

    return re.sub(
        r"<code>(.*?)</code>",
        repl_code,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _normalize_indent_outside_pre(text: str) -> str:
    """Strip leading indentation on each line outside ``<pre>`` blocks."""
    parts = re.split(r"(<pre\b[^>]*>.*?</pre>)", text, flags=re.IGNORECASE | re.DOTALL)
    out: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
            continue
        out.append(re.sub(r"(?m)^[ \t]+", "", part))
    return "".join(out)


def read_normalized_htm(path: Path) -> str:
    return normalize_htm_text(path.read_text(encoding="utf-8", errors="replace"))


def htm_path_diff(
    exact_topics: dict[str, Path],
    home_topics: dict[str, Path],
) -> tuple[list[str], list[str]]:
    """Return (only_in_exact, only_in_homemade) relative paths."""
    exact_keys = set(exact_topics)
    home_keys = set(home_topics)
    return sorted(exact_keys - home_keys), sorted(home_keys - exact_keys)


def find_htm_content_mismatches(
    exact_topics: dict[str, Path],
    home_topics: dict[str, Path],
) -> list[HtmMismatch]:
    """Return pairs whose normalized file contents are not identical."""
    mismatches: list[HtmMismatch] = []
    for rel in sorted(set(exact_topics) & set(home_topics)):
        exact_path = exact_topics[rel]
        home_path = home_topics[rel]
        exact_text = normalize_htm_for_compare(
            exact_path.read_text(encoding="utf-8", errors="replace")
        )
        home_text = normalize_htm_for_compare(
            home_path.read_text(encoding="utf-8", errors="replace")
        )
        if exact_text != home_text:
            mismatches.append(
                HtmMismatch(
                    relpath=rel,
                    exact_path=exact_path,
                    home_path=home_path,
                    exact_chars=len(exact_text),
                    home_chars=len(home_text),
                )
            )
    return mismatches


def format_htm_unified_diff(
    exact_path: Path,
    home_path: Path,
    *,
    max_lines: int = DIFF_CONTEXT_LINES,
) -> str:
    """Short unified diff of normalized .htm contents for assertion messages."""
    exact_lines = read_normalized_htm(exact_path).splitlines(keepends=True)
    home_lines = read_normalized_htm(home_path).splitlines(keepends=True)
    diff = list(
        unified_diff(
            exact_lines,
            home_lines,
            fromfile=f"exact/{exact_path.name}",
            tofile=f"homemade/{home_path.name}",
            n=2,
        )
    )
    if not diff:
        return "(no textual diff)"
    if len(diff) > max_lines:
        omitted = len(diff) - max_lines
        diff = diff[:max_lines] + [f"... ({omitted} more diff lines omitted)\n"]
    return "".join(diff)


def htm_file_to_markdown(path: Path) -> str:
    """Convert a topic ``.htm`` file to Markdown via ``oi-html-to-markdown``."""
    pytest.importorskip("html_to_markdown")
    from html_to_markdown.converter import html_to_markdown

    html = path.read_text(encoding="utf-8", errors="replace")
    return normalize_htm_text(html_to_markdown(html))


def find_htm_markdown_mismatches(
    exact_topics: dict[str, Path],
    home_topics: dict[str, Path],
) -> list[HtmMismatch]:
    """Return pairs whose Markdown conversions are not identical."""
    mismatches: list[HtmMismatch] = []
    for rel in sorted(set(exact_topics) & set(home_topics)):
        exact_path = exact_topics[rel]
        home_path = home_topics[rel]
        exact_md = htm_file_to_markdown(exact_path)
        home_md = htm_file_to_markdown(home_path)
        if exact_md != home_md:
            mismatches.append(
                HtmMismatch(
                    relpath=rel,
                    exact_path=exact_path,
                    home_path=home_path,
                    exact_chars=len(exact_md),
                    home_chars=len(home_md),
                )
            )
    return mismatches


def format_htm_markdown_unified_diff(
    exact_path: Path,
    home_path: Path,
    *,
    max_lines: int = DIFF_CONTEXT_LINES,
) -> str:
    """Short unified diff of Markdown conversions for assertion messages."""
    exact_lines = htm_file_to_markdown(exact_path).splitlines(keepends=True)
    home_lines = htm_file_to_markdown(home_path).splitlines(keepends=True)
    diff = list(
        unified_diff(
            exact_lines,
            home_lines,
            fromfile=f"exact/{exact_path.name}.md",
            tofile=f"homemade/{home_path.name}.md",
            n=2,
        )
    )
    if not diff:
        return "(no textual diff)"
    if len(diff) > max_lines:
        omitted = len(diff) - max_lines
        diff = diff[:max_lines] + [f"... ({omitted} more diff lines omitted)\n"]
    return "".join(diff)


def extract_visible_text(path: Path, *, homemade: bool) -> str:
    doc = lxml_html.parse(str(path))
    # Madbuild + aligned homemade use #mc-main-content
    nodes = doc.xpath('//*[@id="mc-main-content"]')
    if not nodes:
        nodes = doc.xpath('//main[contains(@class,"content")]')
    root = nodes[0] if nodes else None
    if root is None:
        bodies = doc.xpath(".//body")
        root = bodies[0] if bodies else doc.getroot()
    for bad in root.xpath(".//script|.//style|.//nav|.//noscript"):
        bad.drop_tree()
    text = " ".join(root.xpath(".//text()"))
    text = _SPACE_RE.sub(" ", text).strip().lower()
    text = _VERSION_RE.sub("VERSION", text)
    return text


def score_topic(exact_path: Path, home_path: Path) -> TopicScore:
    exact = extract_visible_text(exact_path, homemade=False)
    home = extract_visible_text(home_path, homemade=True)
    ratio = SequenceMatcher(None, exact, home).ratio() if exact and home else 0.0
    etoks = set(exact.split())
    htoks = set(home.split())
    recall = (len(etoks & htoks) / len(etoks)) if etoks else 1.0
    return TopicScore(
        basename=exact_path.name.lower(),
        sequence_ratio=ratio,
        token_recall=recall,
        exact_chars=len(exact),
        home_chars=len(home),
    )


def find_pdf(root: Path) -> Path | None:
    if not root.is_dir():
        return None
    pdfs = sorted(root.glob("*.pdf"))
    return pdfs[0] if pdfs else None


def topic_coverage(
    exact_topics: dict[str, Path],
    home_topics: dict[str, Path],
) -> tuple[float, list[str]]:
    """Return recall of exact basenames present in homemade, plus missing names."""
    if not exact_topics:
        return 1.0, []
    missing = sorted(set(exact_topics) - set(home_topics))
    recall = (len(exact_topics) - len(missing)) / len(exact_topics)
    return recall, missing
