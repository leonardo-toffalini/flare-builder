from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from flare_builder.batch_loader import load_batch_target_names
from flare_builder.build import build_target
from flare_builder.parallel import build_batch
from flare_builder.project import resolve_project_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flare_builder",
        description="Homemade MadCap Flare-compatible documentation builder (MVP).",
    )
    parser.add_argument(
        "-project",
        required=True,
        dest="project",
        help="Path to .flprj file or project directory",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "-target",
        dest="target",
        help=(
            "Path to a .fltar file "
            "(e.g. Project/Targets/FeatureGuide-HTML5.fltar)"
        ),
    )
    group.add_argument(
        "-batch",
        dest="batch",
        help="Batch target name or path (e.g. all-HTML5.flbat)",
    )
    group.add_argument(
        "-all",
        action="store_true",
        dest="all_targets",
        help="Build every .fltar under Project/Targets",
    )
    parser.add_argument(
        "-workers",
        type=int,
        default=os.cpu_count() or 1,
        help="Parallel workers for batch builds (default: CPU count)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    try:
        project_root = resolve_project_root(args.project)
    except FileNotFoundError as exc:
        logging.error("%s", exc)
        return 1

    if args.target:
        result = build_target(project_root, args.target)
        if result.success:
            logging.info("OK %s → %s", result.target_name, result.output_dir)
            return 0
        logging.error("FAILED %s: %s", result.target_name, result.error)
        return 1

    if args.all_targets:
        targets_dir = project_root / "Project" / "Targets"
        names = sorted(str(p) for p in targets_dir.glob("*.fltar"))
        if not names:
            logging.error("No .fltar files in %s", targets_dir)
            return 1
    else:
        try:
            names = load_batch_target_names(project_root, args.batch)
        except (FileNotFoundError, ValueError) as exc:
            logging.error("%s", exc)
            return 1

    results = build_batch(project_root, names, workers=args.workers)
    failed = [r for r in results if not r.success]
    for r in results:
        if r.success:
            logging.info("OK %s → %s", r.target_name, r.output_dir)
        else:
            logging.error("FAILED %s: %s", r.target_name, r.error)

    if failed:
        logging.error("%d of %d targets failed", len(failed), len(results))
        return 1
    logging.info("All %d targets succeeded", len(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
