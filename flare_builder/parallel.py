from __future__ import annotations

import logging
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from flare_builder.build import build_target
from flare_builder.models import BuildResult

logger = logging.getLogger(__name__)


def _worker(args: tuple[str, str]) -> BuildResult:
    project_root_str, target_name = args
    # Reconfigure logging in worker
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(process)d] %(levelname)s %(message)s",
    )
    return build_target(Path(project_root_str), target_name)


def build_batch(
    project_root: Path,
    target_names: list[str],
    workers: int | None = None,
) -> list[BuildResult]:
    workers = workers or os.cpu_count() or 1
    workers = max(1, min(workers, len(target_names)))
    logger.info(
        "Batch build: %d targets with %d workers",
        len(target_names),
        workers,
    )

    results: list[BuildResult] = []
    if workers == 1 or len(target_names) == 1:
        for name in target_names:
            results.append(build_target(project_root, name))
        return results

    root_str = str(project_root.resolve())
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_worker, (root_str, name)): name for name in target_names
        }
        for fut in as_completed(futures):
            name = futures[fut]
            try:
                results.append(fut.result())
            except Exception as exc:
                logger.exception("Worker crashed for %s", name)
                results.append(
                    BuildResult(
                        target_name=Path(name).stem,
                        success=False,
                        error=str(exc),
                    )
                )
    # Preserve input order (accept full paths or bare target names)
    by_name = {r.target_name: r for r in results}
    ordered: list[BuildResult] = []
    for name in target_names:
        stem = Path(name).stem
        if name in by_name:
            ordered.append(by_name[name])
        elif stem in by_name:
            ordered.append(by_name[stem])
    return ordered
