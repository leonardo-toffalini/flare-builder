from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from lxml import etree

logger = logging.getLogger(__name__)

_VAR_BRACKET = re.compile(r"\[%=([^\]]+)%\]")

# Flare DateTime format tokens → strftime (handled in _strftime_pattern)

def _strftime_pattern(flare_fmt: str) -> str:
    """Convert Flare DateTime format (e.g. 'dd MMMM yyyy, HH:mm') to strftime."""
    # Avoid partial replacements by using placeholders
    tokens = [
        ("yyyy", "\x00Y\x00"),
        ("yy", "\x00y\x00"),
        ("MMMM", "\x00B\x00"),
        ("MMM", "\x00b\x00"),
        ("MM", "\x00m\x00"),
        ("dd", "\x00d\x00"),
        ("HH", "\x00H\x00"),
        ("mm", "\x00M\x00"),
        ("ss", "\x00S\x00"),
    ]
    out = flare_fmt
    for src, dest in tokens:
        out = out.replace(src, dest)
    mapping = {
        "\x00Y\x00": "%Y",
        "\x00y\x00": "%y",
        "\x00B\x00": "%B",
        "\x00b\x00": "%b",
        "\x00m\x00": "%m",
        "\x00d\x00": "%d",
        "\x00H\x00": "%H",
        "\x00M\x00": "%M",
        "\x00S\x00": "%S",
    }
    for src, dest in mapping.items():
        out = out.replace(src, dest)
    return out


def evaluate_datetime(fmt: str, when: datetime | None = None) -> str:
    when = when or datetime.now()
    pattern = _strftime_pattern(fmt.strip() or "dd MMMM yyyy, HH:mm")
    try:
        return when.strftime(pattern)
    except ValueError:
        return when.strftime("%d %B %Y, %H:%M")


class VariableStore:
    """Flare variable sets: SetName.VariableName → value."""

    def __init__(self) -> None:
        self._vars: dict[str, str] = {}
        self._types: dict[str, str] = {}

    def load_project_sets(self, project_root: Path) -> None:
        var_dir = project_root / "Project" / "VariableSets"
        if not var_dir.is_dir():
            return
        now = datetime.now()
        for path in sorted(var_dir.glob("*.flvar")):
            set_name = path.stem
            try:
                tree = etree.parse(str(path))
            except etree.XMLSyntaxError as exc:
                logger.warning("Skipping unreadable variable set %s: %s", path, exc)
                continue
            for var in tree.getroot().findall("Variable"):
                name = var.get("Name")
                if not name:
                    continue
                key = f"{set_name}.{name}"
                var_type = (var.get("Type") or "").strip()
                self._types[key] = var_type
                # Prefer full inner markup (variables may contain <a> links)
                parts: list[str] = []
                if var.text and var.text.strip():
                    parts.append(var.text)
                for child in var:
                    parts.append(etree.tostring(child, encoding="unicode"))
                    if child.tail:
                        parts.append(child.tail)
                value = "".join(parts).strip()
                evaluated = var.get("EvaluatedDefinition")
                if evaluated and evaluated.strip() and evaluated.strip() != "Some text":
                    if not value:
                        value = evaluated.strip()
                if var_type == "DateTime":
                    # Text / EvaluatedDefinition hold the format pattern
                    fmt = value or evaluated or "dd MMMM yyyy, HH:mm"
                    value = evaluate_datetime(fmt, now)
                self._vars[key] = value

    def apply_overrides(self, overrides: dict[str, str]) -> None:
        for key, value in overrides.items():
            normalized = key.replace("/", ".")
            self._vars[normalized] = value

    def get(self, name: str, default: str = "") -> str:
        key = name.replace("/", ".")
        if key in self._vars:
            return self._vars[key]
        if key.startswith("System."):
            return default or ""
        return default

    def resolve_text(self, text: str) -> str:
        if not text:
            return text

        def repl(match: re.Match[str]) -> str:
            return self.get(match.group(1).strip())

        current = text
        for _ in range(5):
            nxt = _VAR_BRACKET.sub(repl, current)
            if nxt == current:
                break
            current = nxt
        return current
