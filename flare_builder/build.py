from __future__ import annotations

import getpass
import logging
from pathlib import Path

from flare_builder.conditions import ConditionFilter
from flare_builder.html_site import write_html_site
from flare_builder.madbuild_body import emit_madbuild_body
from flare_builder.meta_tags import merge_metas
from flare_builder.models import BuildResult, TargetConfig, TocEntry
from flare_builder.pdf_backend import get_default_backend
from flare_builder.project import project_path
from flare_builder.target_loader import load_target
from flare_builder.toc import flatten_topics, load_toc
from flare_builder.transform import (
    extract_body_inner,
    patch_heading_levels,
    topic_title,
    transform_topic,
)
from flare_builder.variables import VariableStore

logger = logging.getLogger(__name__)


def output_dir_for(project_root: Path, target_name: str) -> Path:
    user = getpass.getuser()
    return project_root / "Output" / user / target_name


def build_target(
    project_root: Path,
    target_name: str,
    *,
    pdf_backend=None,
) -> BuildResult:
    warnings: list[str] = []
    try:
        target = load_target(project_root, target_name)
        out_dir = output_dir_for(project_root, target.name)
        out_dir.mkdir(parents=True, exist_ok=True)

        log_path = out_dir / "build.log"
        file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )
        root_logger = logging.getLogger()
        root_logger.addHandler(file_handler)

        try:
            logger.info("Building target %s (%s)", target.name, target.type)
            result = _build_impl(project_root, target, out_dir, pdf_backend)
            result.warnings = warnings
            return result
        finally:
            root_logger.removeHandler(file_handler)
            file_handler.close()
    except Exception as exc:
        logger.exception("Build failed for %s", target_name)
        return BuildResult(
            target_name=target_name,
            success=False,
            error=str(exc),
            warnings=warnings,
        )


def _build_impl(
    project_root: Path,
    target: TargetConfig,
    out_dir: Path,
    pdf_backend,
) -> BuildResult:
    variables = VariableStore()
    variables.load_project_sets(project_root)
    variables.apply_overrides(target.variables)

    cond = ConditionFilter.from_expression(target.condition_expression)
    toc_tree = load_toc(project_root, target.master_toc)
    # Resolve titles that use variables
    _resolve_toc_titles(toc_tree, variables)

    entries = flatten_topics(toc_tree, cond)
    logger.info("TOC topics after conditions: %d", len(entries))

    # PDF keeps DOM transforms; HTML5 uses text-preserving madbuild body emit.
    use_madbuild_body = target.type.upper() != "PDF" and target.type != "PDF"

    # Topics present in this target's TOC (after conditions). Used so MadCap:xref
    # to pages outside the HTML5 output degrade to a span instead of a dead link.
    built_topics: frozenset[Path] | None = None
    if use_madbuild_body:
        built: set[Path] = set()
        for entry in entries:
            if not entry.link:
                continue
            path = project_path(project_root, entry.link)
            if path.is_file():
                built.add(path.resolve())
        built_topics = frozenset(built)

    transformed: list = []
    autonum_counters: dict[str, int] = {}
    seen_links: dict[str, TocEntry] = {}
    for entry in entries:
        if not entry.link:
            continue
        # MadCap TOCs can list the same topic more than once; only the first
        # occurrence contributes to global Figure/Table autonumber sequences.
        # data-mc-toc-path uses the *last* TOC depth (madbuild breadcrumb).
        link_key = entry.link.replace("\\", "/").lower()
        if link_key in seen_links:
            seen_links[link_key].depth = entry.depth
            continue
        seen_links[link_key] = entry
        topic_path = project_path(project_root, entry.link)
        if not topic_path.is_file():
            logger.warning("Missing topic: %s", entry.link)
            continue

        if use_madbuild_body:
            body_html = emit_madbuild_body(
                topic_path,
                project_root,
                variables,
                cond,
                autonum_counters=autonum_counters,
                built_topics=built_topics,
            )
            if body_html is None:
                continue
            # Lightweight DOM parse for title fallback only
            root = transform_topic(topic_path, project_root, variables, cond)
            title = topic_title(root, Path(entry.link).stem) if root is not None else Path(entry.link).stem
            entry.title = title
            transformed.append((entry, topic_path, root, body_html))
        else:
            root = transform_topic(topic_path, project_root, variables, cond)
            if root is None:
                continue
            if target.patch_heading_levels and target.type.upper() == "PDF":
                patch_heading_levels(root, entry.depth)
            title = topic_title(root, Path(entry.link).stem)
            entry.title = title
            transformed.append((entry, topic_path, root))

    if not transformed:
        raise RuntimeError(f"No topics produced for target {target.name}")

    resolved_output = variables.resolve_text(target.output_file)
    metas = merge_metas(project_root, target.metas, variables)

    if target.type.upper() == "PDF" or target.type == "PDF":
        _build_pdf(
            project_root=project_root,
            target=target,
            out_dir=out_dir,
            transformed=transformed,
            stylesheet=target.master_stylesheet,
            output_file=resolved_output,
            pdf_backend=pdf_backend,
            variables=variables,
        )
    else:
        write_html_site(
            output_dir=out_dir,
            project_root=project_root,
            transformed=transformed,
            toc_tree=toc_tree,
            stylesheet=target.master_stylesheet,
            output_file=resolved_output,
            make_lower=target.make_file_lower_case,
            target_name=target.name,
            metas=metas,
            guide_title=metas.get("booktitle")
            or variables.get("CommonVariables.GuideName")
            or target.name,
            variables=variables,
        )

    logger.info("Build succeeded: %s → %s", target.name, out_dir)
    return BuildResult(target_name=target.name, success=True, output_dir=out_dir)


def _resolve_toc_titles(entries, variables: VariableStore) -> None:
    for entry in entries:
        if entry.title:
            entry.title = variables.resolve_text(entry.title)
        _resolve_toc_titles(entry.children, variables)


def _build_pdf(
    *,
    project_root: Path,
    target: TargetConfig,
    out_dir: Path,
    transformed: list,
    stylesheet: str | None,
    output_file: str,
    pdf_backend,
    variables: VariableStore,
) -> None:
    import shutil

    from flare_builder.html_site import _copy_stylesheet
    from flare_builder.paths import is_proxy_or_front_matter

    if out_dir.exists():
        for child in list(out_dir.iterdir()):
            if child.name == "build.log":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    css_href = ""
    if stylesheet:
        css_href = _copy_stylesheet(project_root, stylesheet, out_dir / "Resources")

    # Logo for first-page header (madbuild page layout decoration)
    logo_src = project_root / "Content" / "Resources" / "Images" / "Common" / "Logo.png"
    logo_html = ""
    if logo_src.is_file():
        logo_dir = out_dir / "Resources" / "Images" / "Common"
        logo_dir.mkdir(parents=True, exist_ok=True)
        logo_dst = logo_dir / "Logo.png"
        shutil.copy2(logo_src, logo_dst)
        logo_html = (
            f'<div class="pdf-logo-header">'
            f'<img src="{logo_dst.resolve().as_uri()}" alt="One Identity" />'
            f"</div>"
        )

    sections: list[str] = []
    content_index = 0
    for entry, topic_path, root in transformed:
        if is_proxy_or_front_matter(entry.link):
            continue
        body = extract_body_inner(root)
        body = _absolutize_assets(body, topic_path, project_root)
        # Only force a new page on TOC chapter breaks (not every topic)
        page_break = ""
        if content_index > 0 and entry.break_type == "chapter":
            page_break = "page-break-before: always;"
        prefix = logo_html if content_index == 0 else ""
        first_class = " topic-first" if content_index == 0 else ""
        chapter_class = " topic-chapter" if (
            content_index > 0 and entry.break_type == "chapter"
        ) else ""
        sections.append(
            f'<section class="topic{first_class}{chapter_class}" style="{page_break}">'
            f"{prefix}{body}</section>"
        )
        content_index += 1

    css_link = ""
    if stylesheet and css_href:
        # css_href is Resources/Stylesheets/<lowercase-name>
        css_link = f'<link rel="stylesheet" href="{css_href}" />'
    # Prefer Flare CommonStyles for look; only add PDF chrome helpers here.
    # Chromium scales fonts when page.pdf left/right margins are set, so use
    # @page top/bottom + body side padding instead (matches Flare 1in inset).
    # Chapter_RN_Fix: Padding 1in; ChapterTitle body frame Y=1.083in; footer ~0.94in.
    # Footer is stamped after render (see stamp_rn_footer) — Playwright chrome
    # cannot be positioned correctly without side margins that shrink fonts.
    print_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{_esc(Path(output_file).stem)}</title>
  {css_link}
  <style>
    @page {{
      size: A4;
      /* 1in top; bottom band matches exact content end (~y=712) + footer */
      margin: 72pt 0 120pt 0;
    }}
    html, body {{
      margin: 0;
      padding: 0;
      font-family: Verdana, Arial, sans-serif;
    }}
    body {{
      /* 1in left/right — same as page layout PaddingLeft/Right */
      padding: 0 72pt;
    }}
    /* First page = ChapterTitle: body frame starts at Y=1.083in below page top */
    .topic-first {{
      padding-top: 137pt;
    }}
    .pdf-logo-header {{
      text-align: right;
      /* Pull logo up into the ChapterTitle decoration band above body text */
      margin: -129pt 0 79pt 0;
    }}
    .pdf-logo-header img {{
      height: 32pt;
      width: auto;
      max-width: 220px;
    }}
    img {{ max-width: 100%; }}
    div.Note {{
      page-break-inside: avoid;
    }}
  </style>
</head>
<body>
{''.join(sections)}
</body>
</html>
"""
    print_path = out_dir / "_print.html"
    print_path.write_text(print_html, encoding="utf-8")

    pdf_name = Path(output_file).name
    if not pdf_name.lower().endswith(".pdf"):
        pdf_name = Path(pdf_name).stem + ".pdf"
    pdf_path = out_dir / pdf_name

    product = variables.get("CommonVariables.ProductNameLong") or variables.get(
        "General.product", "Product"
    )
    version = variables.get("CommonVariables.Version", "")
    guide = variables.get("CommonVariables.GuideName") or "Document"
    product_line = f"{product} {version}".strip()

    backend = pdf_backend or get_default_backend()
    backend.render(
        print_path,
        pdf_path,
        footer_template=None,
        header_template=None,
        margin={
            "top": "0",
            "bottom": "0",
            "left": "0",
            "right": "0",
        },
    )

    from flare_builder.pdf_backend.footer_stamp import stamp_rn_footer

    stamp_rn_footer(pdf_path, product_line=product_line, guide=guide)
    logger.info("Wrote PDF %s", pdf_path)


def _absolutize_assets(body_html: str, topic_path: Path, project_root: Path) -> str:
    from lxml import etree, html as lxml_html

    try:
        root = etree.fromstring(f"<div>{body_html}</div>")
    except etree.XMLSyntaxError:
        root = lxml_html.fragment_fromstring(body_html, create_parent="div")

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ("src",):
            val = el.get(attr)
            if not val or val.startswith(("http://", "https://", "data:", "file:")):
                continue
            ref = val.split("#")[0].replace("\\", "/")
            if ref.startswith("/"):
                asset = project_path(project_root, ref)
            else:
                asset = (topic_path.parent / ref).resolve()
            if asset.is_file():
                el.set(attr, asset.as_uri())

    children = "".join(
        etree.tostring(c, encoding="unicode", method="html") for c in root
    )
    return (root.text or "") + children


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
