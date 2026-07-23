from __future__ import annotations

import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree

from flare_builder.madbuild_body import _BODY_RE
from flare_builder.models import TocEntry
from flare_builder.paths import (
    content_rel_to_web_path,
    is_proxy_or_front_matter,
    path_to_help_system,
)
from flare_builder.project import project_path
from flare_builder.toc_data import write_flare_toc_js
from flare_builder.transform import extract_body_inner, topic_title
from flare_builder.variables import VariableStore

logger = logging.getLogger(__name__)

_URL_IN_CSS = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")
RUNTIME_ROOT = Path(__file__).resolve().parent / "runtime" / "webhelp"
_STYLE_FRAGMENT = (RUNTIME_ROOT / "topic_style.html.fragment").read_text(encoding="utf-8")
_BODY_CHROME_FRAGMENT = (RUNTIME_ROOT / "topic_body_chrome.html.fragment").read_text(
    encoding="utf-8"
)


def write_html_site(
    *,
    output_dir: Path,
    project_root: Path,
    transformed: list[tuple],
    toc_tree: list[TocEntry],
    stylesheet: str | None,
    output_file: str,
    make_lower: bool,
    target_name: str,
    metas: dict[str, str] | None = None,
    guide_title: str | None = None,
    variables: VariableStore | None = None,
) -> Path:
    """Emit madbuild-like WebHelp2 layout under output_dir.

    ``transformed`` entries are ``(TocEntry, Path, root_or_None, body_html|None)``.
    When ``body_html`` is provided it is used as the topic body (madbuild text
    path); otherwise ``root`` is serialized via ``extract_body_inner``.
    """
    if output_dir.exists():
        # Clear previous homemade flat layout leftovers carefully
        for child in list(output_dir.iterdir()):
            if child.name in {"build.log"}:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)
    metas = metas or {}

    # --- runtime chrome ---
    _copy_runtime(output_dir)

    resources_dir = output_dir / "resources"
    resources_dir.mkdir(exist_ok=True)
    styles_dir = resources_dir / "stylesheets"
    styles_dir.mkdir(exist_ok=True)
    images_dir = resources_dir / "images"
    images_dir.mkdir(exist_ok=True)
    table_dir = resources_dir / "tablestyles"
    table_dir.mkdir(exist_ok=True)

    css_name = None
    if stylesheet:
        css_name = _copy_stylesheet_lower(project_root, stylesheet, styles_dir)

    # Copy table styles used by content
    _copy_table_styles(project_root, table_dir)

    topic_web_paths: dict[str, str] = {}
    pages: list[dict] = []

    for item in transformed:
        if len(item) == 4:
            entry, topic_path, root, body_html = item
        else:
            entry, topic_path, root = item
            body_html = None
        if is_proxy_or_front_matter(entry.link):
            continue
        proj_rel = topic_path.relative_to(project_root).as_posix()
        web = content_rel_to_web_path(project_root, topic_path, make_lower=make_lower)
        topic_web_paths[proj_rel] = web
        if root is not None:
            title = topic_title(root, entry.title or topic_path.stem)
        else:
            title = entry.title or topic_path.stem
        # Prefer title from emitted body h1 when using text path
        if body_html:
            from_h1 = _title_from_body_h1(body_html)
            if from_h1 is not None:
                title = from_h1
        from flare_builder.madbuild_body import topic_html_conditions

        pages.append(
            {
                "entry": entry,
                "topic_path": topic_path,
                "root": root,
                "body_html": body_html,
                "web": web,
                "title": title,
                "proj_rel": proj_rel,
                "html_conditions": topic_html_conditions(topic_path),
                "topic_metas": _topic_head_metas(topic_path),
            }
        )

    if not pages:
        raise RuntimeError("No topics to write for HTML5 output")

    # Build TOC path map including any TOC-linked topics we emitted
    toc_stem = _toc_stem(target_name)
    toc_rel = write_flare_toc_js(
        output_dir=output_dir,
        toc_name=toc_stem,
        toc_tree=toc_tree,
        project_root=project_root,
        topic_web_paths=topic_web_paths,
        make_lower=make_lower,
    )

    entry_basename = Path(output_file).name
    if make_lower:
        entry_basename = entry_basename.lower()
    if not entry_basename.endswith((".html", ".htm")):
        entry_basename = Path(entry_basename).stem + ".html"
    help_xml_name = Path(entry_basename).stem + ".xml"
    booktitle = guide_title or metas.get("booktitle") or target_name

    default_url = pages[0]["web"]
    # Prefer intro-like first real topic from TOC order (pages already TOC order)
    for page in pages:
        if "intro" in Path(page["web"]).stem:
            default_url = page["web"]
            break

    _write_help_system(
        output_dir=output_dir,
        default_url=default_url,
        output_file=entry_basename,
        toc_rel=toc_rel,
        help_xml_name=help_xml_name,
    )
    _write_entry_html(output_dir / entry_basename)
    _write_mcwebhelp(output_dir / (Path(entry_basename).stem + ".mcwebhelp"), default_url)
    _write_search_htm(
        output_dir=output_dir,
        help_xml_name=help_xml_name,
        booktitle=booktitle,
        metas=metas,
        css_name=css_name,
    )
    _write_data_stubs(output_dir)

    for page in pages:
        body_html = page.get("body_html")
        if body_html is None:
            body_html = extract_body_inner(page["root"])
        body_html = _rewrite_topic_assets(
            body_html,
            page["topic_path"],
            project_root,
            page["web"],
            topic_web_paths,
            resources_dir,
            make_lower=make_lower,
        )
        depth_prefix = path_to_help_system(page["web"])
        body_html = _rewrite_table_style_urls(body_html, depth_prefix)
        toc_path = _toc_path_for_depth(page["entry"].depth)
        # Live body styles first; if none remain, fall back to source-body
        # references (DoNotPublish-only topics still get their tablestyle link).
        table_styles = _table_styles_for_topic(page["topic_path"], body_html)
        page_metas = dict(metas)
        for key, value in (page.get("topic_metas") or {}).items():
            resolved = variables.resolve_text(value).strip() if variables else value.strip()
            if resolved:
                page_metas[key] = resolved
        html = _topic_html(
            title=page["title"],
            body_html=body_html,
            help_xml_name=help_xml_name,
            path_to_help=depth_prefix,
            toc_path=toc_path,
            css_name=css_name,
            metas=page_metas,
            table_styles=table_styles,
            html_conditions=page.get("html_conditions") or "",
        )
        out_path = output_dir / page["web"]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8", newline="\n")

    logger.info("Wrote %d topics under %s", len(pages), output_dir)
    return output_dir / entry_basename


def _toc_stem(target_name: str) -> str:
    # FeatureGuide-HTML5 → FeatureGuide
    name = target_name
    for suffix in ("-HTML5", "-PDF", "-html5", "-pdf"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name


def _copy_runtime(output_dir: Path) -> None:
    skins_src = RUNTIME_ROOT / "Skins"
    scripts_src = RUNTIME_ROOT / "Scripts"
    if not skins_src.is_dir() or not scripts_src.is_dir():
        logger.warning(
            "WebHelp runtime missing at %s — HTML chrome will be incomplete",
            RUNTIME_ROOT,
        )
        return
    skins_dst = output_dir / "Skins"
    scripts_dst = output_dir / "resources" / "Scripts"
    if skins_dst.exists():
        shutil.rmtree(skins_dst)
    shutil.copytree(skins_src, skins_dst)
    scripts_dst.parent.mkdir(parents=True, exist_ok=True)
    if scripts_dst.exists():
        shutil.rmtree(scripts_dst)
    shutil.copytree(scripts_src, scripts_dst)


def _copy_stylesheet_lower(project_root: Path, stylesheet: str, styles_dir: Path) -> str:
    src = project_path(project_root, stylesheet)
    if not src.is_file():
        logger.warning("Stylesheet not found: %s", stylesheet)
        return ""
    dest_name = src.name.lower()
    dest = styles_dir / dest_name
    shutil.copy2(src, dest)
    try:
        css_text = src.read_text(encoding="utf-8", errors="ignore")
        for match in _URL_IN_CSS.finditer(css_text):
            ref = match.group(1).strip()
            if ref.startswith(("data:", "http:", "https:")):
                continue
            asset = (src.parent / ref).resolve()
            if asset.is_file():
                out = (styles_dir / Path(ref)).resolve()
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(asset, out)
    except OSError as exc:
        logger.warning("Could not copy CSS assets: %s", exc)
    return dest_name


def _copy_table_styles(project_root: Path, table_dir: Path) -> None:
    src_dir = project_root / "Content" / "Resources" / "TableStyles"
    if not src_dir.is_dir():
        return
    for css in src_dir.glob("*.css"):
        shutil.copy2(css, table_dir / css.name.lower())


def _write_help_system(
    *,
    output_dir: Path,
    default_url: str,
    output_file: str,
    toc_rel: str,
    help_xml_name: str,
) -> None:
    data = output_dir / "Data"
    data.mkdir(exist_ok=True)
    build_time = datetime.now(timezone.utc).strftime("%m/%d/%Y %I:%M:%S %p")
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<WebHelpSystem DefaultUrl="{default_url}" OutputFile="{output_file}" '
        f'Toc="{toc_rel}" Index="Data/Index.js" Concepts="Data/Concepts.js" '
        f'SearchDatabase="Data/Search.js" Synonyms="Data/Synonyms.xml" '
        f'SearchUrl="search.htm" PathToScriptsFolder="resources/Scripts/" '
        f'Multilingual="false" Skins="" BuildTime="{build_time}" '
        f'BuildVersion="flare_builder-0.1.0" TargetType="WebHelp2" '
        f'SkinTemplateFolder="Skin/" InPreviewMode="false" TopNavTocPath="true" '
        f'MoveOutputContentToRoot="true" ReplaceReservedCharacters="false" '
        f'MakeFileLowerCase="true" UseCustomTopicFileExtension="false" '
        f'PreventExternalUrls="true" EnableResponsiveOutput="true" '
        f'IncludeGlossarySearchResults="true" ResultsPerPage="20" '
        f'PartialWordSearch="true" FeaturedSnippetsScopeID="AllFiles" '
        f'FeaturedSnippetsResults="1" KnowledgePanelResults="1" '
        f'IncludeMicroContent="true" xml:lang="en-us" LanguageName="English" '
        f'SearchEngine="MadCapSearch" IncludeCSHRuntime="false" DebugMode="false" '
        f'ShowMadCapBacklink="false" HasELearning="false" />\n'
    )
    (data / "HelpSystem.xml").write_text(xml, encoding="utf-8")
    # Also as the filename MadCap topics reference
    (output_dir / help_xml_name).write_text(xml, encoding="utf-8")

    js_xml = xml.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "")
    help_js = (
        'var xmlHelpSystemData = "";\n'
        f"xmlHelpSystemData += '{js_xml}';\n"
        "MadCap.Utilities.Xhr._FilePathToXmlStringMap.Add('HelpSystem', xmlHelpSystemData);\n"
    )
    (data / "HelpSystem.js").write_text(help_js, encoding="utf-8")


def _write_entry_html(path: Path) -> None:
    path.write_text(
        """<!DOCTYPE html>
<html data-mc-runtime-file-type="Default">
    <head>
        <meta charset="utf-8" />
        <meta http-equiv="X-UA-Compatible" content="IE=Edge" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" /><title>HTML5</title>
        <script type="text/javascript" src="resources/Scripts/jquery.min.js"></script>
        <script defer="defer" type="text/javascript" src="resources/Scripts/plugins.min.js"></script>
        <script defer="defer" type="text/javascript" src="resources/Scripts/require.min.js"></script>
        <script defer="defer" type="text/javascript" src="resources/Scripts/require.config.js"></script>
        <script defer="defer" type="text/javascript" src="resources/Scripts/MadCapAll.js"></script>
    </head>
    <body>
    </body>
</html>
""",
        encoding="utf-8",
    )


def _write_mcwebhelp(path: Path, default_url: str) -> None:
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<WebHelpSystem DefaultUrl="{default_url}" />\n',
        encoding="utf-8",
    )


def _write_search_htm(
    *,
    output_dir: Path,
    help_xml_name: str,
    booktitle: str,
    metas: dict[str, str],
    css_name: str | None,
) -> None:
    css_link = (
        f'<link href="resources/stylesheets/{css_name}" rel="stylesheet" type="text/css" />'
        if css_name
        else ""
    )
    search_metas = dict(metas)
    search_metas.setdefault("booktitle", booktitle)
    meta_tags = _meta_tags(search_metas)
    (output_dir / "search.htm").write_text(
        f"""<!DOCTYPE html>
<html xmlns:MadCap="http://www.madcapsoftware.com/Schemas/MadCap.xsd" lang="en-us" xml:lang="en-us" class="searchTopic templateTopic" data-mc-search-type="Stem" data-mc-help-system-file-name="{help_xml_name}" data-mc-path-to-help-system="" data-mc-searchable="False" data-mc-target-type="WebHelp2" data-mc-runtime-file-type="Topic;Search;Default" data-mc-preload-images="false" data-mc-in-preview-mode="false" data-mc-medium="HTML5">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <meta charset="utf-8" />
        {meta_tags}<title>Search</title>
        <link href="Skins/Default/Stylesheets/Slideshow.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="Skins/Default/Stylesheets/TextEffects.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="Skins/Default/Stylesheets/Topic.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="Skins/Default/Stylesheets/Components/Styles.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="Skins/Default/Stylesheets/Components/Tablet.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="Skins/Default/Stylesheets/Components/Mobile.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        {css_link}
        <script src="resources/Scripts/jquery.min.js" type="text/javascript"></script>
        <script src="resources/Scripts/require.min.js" type="text/javascript" defer="defer"></script>
        <script src="resources/Scripts/require.config.js" type="text/javascript" defer="defer"></script>
        <script src="resources/Scripts/foundation.min.js" type="text/javascript" defer="defer"></script>
        <script src="resources/Scripts/plugins.min.js" type="text/javascript" defer="defer"></script>
        <script src="resources/Scripts/MadCapAll.js" type="text/javascript" defer="defer"></script>
    </head>
    <body>
        <div role="main" id="mc-main-content">
            <h1>Search</h1>
        </div>
    </body>
</html>
""",
        encoding="utf-8",
    )


def _write_data_stubs(output_dir: Path) -> None:
    data = output_dir / "Data"
    data.mkdir(exist_ok=True)
    stubs = {
        "Index.js": "define({numchunks:1,prefix:'Index_Chunk',terms:[]});\n",
        "Index_Chunk0.js": "define({});\n",
        "Concepts.js": "define({});\n",
        "Search.js": "define({r:0.5,st:'Stem',n:0,t:[],m:[],u:[],s:[],p:[]});\n",
        "Synonyms.js": "define({});\n",
        "Synonyms.xml": '<?xml version="1.0" encoding="utf-8"?>\n<Synonyms />\n',
        "Breakpoints.js": "define({tablet:1279,mobile:767});\n",
        "Language.js": "define({language:'en-us'});\n",
        "MicroContentScopes.js": "define({});\n",
        "FullToc.js": "define({tree:{n:[]}});\n",
        "FullToc.xml": '<?xml version="1.0" encoding="utf-8"?>\n<CatapultToc Version="1" />\n',
    }
    for name, content in stubs.items():
        (data / name).write_text(content, encoding="utf-8")


def _meta_tags(metas: dict[str, str]) -> str:
    """Emit meta tags in sorted name order (madbuild), skipping empties."""
    parts: list[str] = []
    for key in sorted(metas.keys(), key=lambda s: s.lower()):
        value = metas[key]
        if not value:
            continue
        parts.append(f'<meta name="{_esc(key)}" content="{_esc(value)}" />')
    return "\n        ".join(parts)


def _toc_path_for_depth(depth: int) -> str:
    """Unresolved TopNavTocPath placeholders used by madbuild."""
    if depth <= 0:
        return ""
    return "|".join(["[%=System.LinkedTitle%]"] * depth)


def _script_tag(src: str, *, defer: bool = False) -> str:
    defer_attr = ' defer="defer"' if defer else ""
    return (
        f'<script src="{src}" type="text/javascript"{defer_attr}>\n'
        f"        </script>"
    )


def _table_styles_for_topic(topic_path: Path, body_html: str) -> list[str]:
    """Table style CSS basenames for topic ``<link>`` tags.

    Prefer styles still referenced in the emitted body. When every table was
    stripped (e.g. DoNotPublish-only topics), fall back to styles referenced
    in the source body so orphaned head links still match madbuild. Unused
    head-only / conditioned-out styles are omitted when a live table remains.
    """
    live = _table_styles_used(body_html)
    if live:
        return live
    return _table_styles_from_source_body(topic_path)


def _table_styles_from_source_body(topic_path: Path) -> list[str]:
    """Styles referenced in the topic source ``<body>`` (pre-condition strip)."""
    try:
        raw = topic_path.read_text(encoding="utf-8")
    except OSError:
        return []
    body_m = _BODY_RE.search(raw)
    if not body_m:
        return []
    return _table_styles_used(body_m.group(1))


def _table_styles_used(body_html: str) -> list[str]:
    """Return lowercased table style CSS basenames referenced in the body."""
    found: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(
        r"mc-table-style:\s*url\(['\"]?([^'\")]+)['\"]?\)",
        body_html,
        re.IGNORECASE,
    ):
        name = Path(match.group(1).replace("\\", "/")).name.lower()
        if name and name not in seen:
            seen.add(name)
            found.append(name)
    return found


def _rewrite_table_style_urls(body_html: str, path_to_help: str) -> str:
    """Point mc-table-style urls at output resources/tablestyles (lowercased)."""

    def repl(match: re.Match[str]) -> str:
        raw = match.group(1).replace("\\", "/")
        name = Path(raw).name.lower()
        return f"mc-table-style: url('{path_to_help}resources/tablestyles/{name}')"

    return re.sub(
        r"mc-table-style:\s*url\(['\"]?([^'\")]+)['\"]?\)",
        repl,
        body_html,
        flags=re.IGNORECASE,
    )

def _topic_html(
    *,
    title: str,
    body_html: str,
    help_xml_name: str,
    path_to_help: str,
    toc_path: str,
    css_name: str | None,
    metas: dict[str, str],
    table_styles: list[str] | None = None,
    html_conditions: str = "",
) -> str:
    css_link = (
        f'<link href="{path_to_help}resources/stylesheets/{css_name}" '
        f'rel="stylesheet" type="text/css" />'
        if css_name
        else ""
    )
    table_links = "\n        ".join(
        f'<link href="{path_to_help}resources/tablestyles/{name}" '
        f'rel="stylesheet" data-mc-stylesheet-type="table" />'
        for name in (table_styles or [])
    )
    meta_tags = _meta_tags(metas)
    style_block = _STYLE_FRAGMENT.replace("{path_to_help}", path_to_help).rstrip("\n")
    body_chrome = _BODY_CHROME_FRAGMENT.replace("{path_to_help}", path_to_help)
    meta_and_title = (
        f"{meta_tags}<title>{_esc_title(title)}</title>"
        if meta_tags
        else f"<title>{_esc_title(title)}</title>"
    )
    scripts = "\n        ".join(
        [
            _script_tag(f"{path_to_help}resources/Scripts/jquery.min.js"),
            _script_tag(f"{path_to_help}resources/Scripts/purify.min.js", defer=True),
            _script_tag(f"{path_to_help}resources/Scripts/require.min.js", defer=True),
            _script_tag(
                f"{path_to_help}resources/Scripts/require.config.js", defer=True
            ),
            _script_tag(
                f"{path_to_help}resources/Scripts/foundation.min.js", defer=True
            ),
            _script_tag(f"{path_to_help}resources/Scripts/plugins.min.js", defer=True),
            _script_tag(f"{path_to_help}resources/Scripts/MadCapAll.js", defer=True),
        ]
    )
    after_style_parts = [p for p in (css_link, table_links) if p]
    after_style = ("\n        ".join(after_style_parts) + "\n        ") if after_style_parts else ""
    conditions_attr = (
        f' data-mc-conditions="{_esc(html_conditions)}"' if html_conditions else ""
    )
    return f"""<!DOCTYPE html>
<html xmlns:MadCap="http://www.madcapsoftware.com/Schemas/MadCap.xsd" lang="en-us" xml:lang="en-us" data-mc-search-type="Stem" data-mc-help-system-file-name="{help_xml_name}" data-mc-path-to-help-system="{path_to_help}" data-mc-toc-path="{_esc(toc_path)}"{conditions_attr} data-mc-target-type="WebHelp2" data-mc-runtime-file-type="Topic;Default" data-mc-preload-images="false" data-mc-in-preview-mode="false" data-mc-medium="HTML5">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <meta charset="utf-8" />
        <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
        {meta_and_title}
        <link href="{path_to_help}Skins/Default/Stylesheets/Slideshow.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/TextEffects.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/Topic.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/Components/Styles.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/Components/Tablet.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/Components/Mobile.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        <link href="{path_to_help}Skins/Default/Stylesheets/Components/Print.css" rel="stylesheet" type="text/css" data-mc-generated="True" />
        {style_block}
        {after_style}{scripts}
    </head>
    <body>
{body_chrome}        <div role="main" id="mc-main-content">
{body_html}
        </div>
    </body>
</html>"""


def _rewrite_topic_assets(
    body_html: str,
    topic_path: Path,
    project_root: Path,
    web_path: str,
    topic_web_paths: dict[str, str],
    resources_dir: Path,
    *,
    make_lower: bool,
) -> str:
    """Copy local assets and rewrite topic hrefs without disturbing madbuild paths.

    Madbuild keeps lowercased relative image paths (e.g. ``../images/foo.png``)
    and mirrors files under ``guides/…``. Topic-to-topic links are rewritten to
    the emitted web paths.
    """
    output_dir = resources_dir.parent
    attr_re = re.compile(r'\b(src|href)="([^"]+)"', re.IGNORECASE)

    def repl(match: re.Match[str]) -> str:
        attr = match.group(1)
        val = match.group(2)
        if not val or val.startswith(
            ("http://", "https://", "mailto:", "#", "data:", "javascript:")
        ):
            return match.group(0)
        path_part, _, anchor = val.partition("#")
        lower = path_part.lower()

        if attr.lower() == "href" and (
            lower.endswith(".htm") or lower.endswith(".html")
        ):
            target = _resolve_rel(topic_path, project_root, path_part)
            if target and target.is_file():
                try:
                    proj_rel = target.relative_to(project_root).as_posix()
                    mapped = topic_web_paths.get(proj_rel)
                    if not mapped:
                        mapped = content_rel_to_web_path(
                            project_root, target, make_lower=make_lower
                        )
                    rel_href = _relpath(web_path, mapped)
                    new_val = f"{rel_href}#{anchor}" if anchor else rel_href
                    return f'{attr}="{new_val}"'
                except ValueError:
                    pass
            return match.group(0)

        # Images and other assets: mirror under output, keep relative URL
        asset = _resolve_rel(topic_path, project_root, path_part)
        if asset and asset.is_file():
            try:
                dest_rel = content_rel_to_web_path(
                    project_root, asset, make_lower=make_lower
                )
            except ValueError:
                dest_rel = (
                    Path("resources/external") / asset.name.lower()
                ).as_posix()
            dest = output_dir / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                shutil.copy2(asset, dest)
            # Prefer the already-lowercased relative path from the topic
            new_path = path_part.lower() if make_lower else path_part
            new_val = f"{new_path}#{anchor}" if anchor else new_path
            return f'{attr}="{new_val}"'
        return match.group(0)

    return attr_re.sub(repl, body_html)



def _resolve_rel(topic_path: Path, project_root: Path, ref: str) -> Path | None:
    ref = ref.replace("\\", "/")
    if not ref:
        return None
    if ref.startswith("/"):
        return project_path(project_root, ref)
    return (topic_path.parent / ref).resolve()


def _relpath(from_web: str, to_web: str) -> str:
    import os

    return Path(
        os.path.relpath(to_web, start=str(Path(from_web).parent))
    ).as_posix()


def _title_from_body_h1(body_html: str) -> str | None:
    """Derive ``<title>`` text from the emitted body ``<h1>``, or None."""
    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", body_html, re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    h1_inner = m.group(1)
    # Madbuild omits autonumber / Transparent prefix from <title>
    h1_inner = re.sub(
        r'<span class="autonumber">.*?</span>',
        "",
        h1_inner,
        flags=re.IGNORECASE | re.DOTALL,
    )
    plain = re.sub(r"<[^>]+>", "", h1_inner)
    # Drop markup indent before </h1> (newline + spaces). Keep a same-line
    # trailing space that madbuild includes in <title> (xref {paratext} source).
    plain = re.sub(r"\n[ \t]*$", "", plain)
    plain = re.sub(r"[ \t]*\n[ \t]*", " ", plain)
    plain = plain.strip("\n").lstrip(" \t")
    if plain.strip():
        return plain
    return None


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _esc_title(text: str) -> str:
    """Escape title text without double-escaping existing entities.

    Madbuild leaves double-quotes unescaped inside <title>. Source h1 text may
    already contain ``&lt;`` / ``&gt;`` / ``&amp;``.
    """
    # Unescape once so we start from plain text, then escape for HTML.
    plain = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
    )
    return plain.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _topic_head_metas(topic_path: Path) -> dict[str, str]:
    """Read topic-level ``<meta name content>`` from the source head."""
    try:
        raw = topic_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    head_m = re.search(r"<head\b[^>]*>(.*?)</head>", raw, re.IGNORECASE | re.DOTALL)
    if not head_m:
        return {}
    out: dict[str, str] = {}
    for m in re.finditer(
        r'<meta\b[^>]*\bname="([^"]+)"[^>]*\bcontent="([^"]*)"[^>]*/?>',
        head_m.group(1),
        re.IGNORECASE,
    ):
        out[m.group(1)] = m.group(2)
    # Also accept content-before-name order
    for m in re.finditer(
        r'<meta\b[^>]*\bcontent="([^"]*)"[^>]*\bname="([^"]+)"[^>]*/?>',
        head_m.group(1),
        re.IGNORECASE,
    ):
        out.setdefault(m.group(2), m.group(1))
    return out

def _copy_stylesheet(project_root: Path, stylesheet: str, resources_dir: Path) -> str:
    """Copy stylesheet for PDF, resolving CSS custom properties to concrete values."""
    import re

    styles = resources_dir / "Stylesheets"
    styles.mkdir(parents=True, exist_ok=True)
    name = _copy_stylesheet_lower(project_root, stylesheet, styles)
    if not name:
        return ""
    css_path = styles / name
    try:
        text = css_path.read_text(encoding="utf-8", errors="ignore")
        # Collect :root variables
        root_match = re.search(r":root\s*\{([^}]+)\}", text, re.DOTALL)
        vars_map: dict[str, str] = {}
        if root_match:
            for m in re.finditer(
                r"--([A-Za-z0-9_-]+)\s*:\s*([^;]+);", root_match.group(1)
            ):
                vars_map[m.group(1).strip()] = m.group(2).strip()

        def repl(match: re.Match[str]) -> str:
            key = match.group(1).strip()
            return vars_map.get(key, match.group(0))

        resolved = re.sub(r"var\(\s*--([^)]+)\s*\)", repl, text)
        css_path.write_text(resolved, encoding="utf-8")
    except OSError:
        pass
    return f"Resources/Stylesheets/{name}"
