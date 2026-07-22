from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TargetConfig:
    name: str
    path: Path
    type: str  # WebHelp2 / PDF
    master_toc: str
    condition_expression: str
    output_file: str
    master_stylesheet: str | None = None
    master_page: str | None = None
    medium: str | None = None
    make_file_lower_case: bool = False
    patch_heading_levels: bool = False
    variables: dict[str, str] = field(default_factory=dict)
    metas: dict[str, str] = field(default_factory=dict)


@dataclass
class TocEntry:
    title: str
    link: str | None
    children: list[TocEntry] = field(default_factory=list)
    break_type: str | None = None
    conditions: str | None = None
    condition_expression: str | None = None
    depth: int = 0


@dataclass
class BuildResult:
    target_name: str
    success: bool
    output_dir: Path | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
