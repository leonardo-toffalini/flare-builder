from __future__ import annotations

import json
from pathlib import Path

from flare_builder.models import TocEntry
from flare_builder.paths import content_rel_to_web_path, is_proxy_or_front_matter, web_path_to_href


def write_flare_toc_js(
    *,
    output_dir: Path,
    toc_name: str,
    toc_tree: list[TocEntry],
    project_root: Path,
    topic_web_paths: dict[str, str],  # project rel posix → web path
    make_lower: bool,
) -> str:
    """Write Data/Tocs/<name>.js and _Chunk0.js; return relative Toc path."""
    entries: list[dict] = []
    path_map: dict[str, dict] = {}

    def walk(nodes: list[TocEntry]) -> list[dict]:
        result: list[dict] = []
        for node in nodes:
            if is_proxy_or_front_matter(node.link):
                # Still walk children of filtered parents? Usually proxies are leaves.
                child_nodes = walk(node.children)
                result.extend(child_nodes)
                continue
            if not node.link:
                child_nodes = walk(node.children)
                if child_nodes:
                    # synthetic parent without link — uncommon; skip
                    result.extend(child_nodes)
                continue
            try:
                from flare_builder.project import project_path

                topic = project_path(project_root, node.link)
                proj_rel = topic.relative_to(project_root).as_posix()
            except Exception:
                continue
            web = topic_web_paths.get(proj_rel)
            if not web:
                web = content_rel_to_web_path(project_root, topic, make_lower=make_lower)
            href = web_path_to_href(web)
            idx = len(entries)
            item = {"i": idx, "c": 0}
            children = walk(node.children)
            if children:
                item["n"] = children
            result.append(item)
            entries.append(
                {
                    "href": href,
                    "title": node.title or Path(web).stem,
                }
            )
            path_map[href] = {
                "i": [idx],
                "t": [node.title or Path(web).stem],
                "b": [""],
            }
        return result

    tree = {"n": walk(toc_tree)}
    chunk_start = [entries[0]["href"]] if entries else [""]

    tocs_dir = output_dir / "Data" / "Tocs"
    tocs_dir.mkdir(parents=True, exist_ok=True)
    stem = toc_name
    # AMD define blobs (MadCap format)
    meta = {
        "numchunks": 1,
        "prefix": f"{stem}_Chunk",
        "chunkstart": chunk_start,
        "tree": tree,
    }
    # compact JSON then wrap — MadCap uses unquoted keys-ish via JS object;
    # json.dumps is accepted by require/define parsers for this data shape.
    (tocs_dir / f"{stem}.js").write_text(
        "define(" + _js_obj(meta) + ");",
        encoding="utf-8",
    )
    (tocs_dir / f"{stem}_Chunk0.js").write_text(
        "define(" + _js_obj(path_map) + ");",
        encoding="utf-8",
    )
    return f"Data/Tocs/{stem}.js"


def _js_obj(obj: object) -> str:
    """JSON with minimal escaping suitable for define({...})."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
