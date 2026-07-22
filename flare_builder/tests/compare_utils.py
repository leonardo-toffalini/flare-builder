"""Helpers for comparing homemade builder output to madbuild ground truth."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher, unified_diff
from pathlib import Path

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
    - Strip ``xrefformat="..."`` (madbuild emits this inconsistently)
    - Collapse whitespace inside ``mcFormatColor`` spans after line breaks
    """
    text = normalize_htm_text(text)
    text = re.sub(r'\s+xrefformat="[^"]*"', "", text)
    text = re.sub(
        r'(<span style="color: #016b91;" class="mcFormatColor">)\s+',
        r"\1",
        text,
    )
    return text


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
