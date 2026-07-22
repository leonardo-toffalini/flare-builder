from __future__ import annotations

import re
from dataclasses import dataclass


_INCLUDE = re.compile(r"include\[(.*?)\]", re.IGNORECASE | re.DOTALL)
_EXCLUDE = re.compile(r"exclude\[(.*?)\]", re.IGNORECASE | re.DOTALL)
_TAG_SPLIT = re.compile(r"\s+or\s+", re.IGNORECASE)


@dataclass(frozen=True)
class ConditionFilter:
    include: frozenset[str]
    exclude: frozenset[str]

    @classmethod
    def from_expression(cls, expression: str) -> ConditionFilter:
        if not expression or not expression.strip():
            return cls(include=frozenset(), exclude=frozenset())
        include: set[str] = set()
        exclude: set[str] = set()
        for match in _INCLUDE.finditer(expression):
            include.update(_parse_tag_list(match.group(1)))
        for match in _EXCLUDE.finditer(expression):
            exclude.update(_parse_tag_list(match.group(1)))
        return cls(include=frozenset(include), exclude=frozenset(exclude))

    def allows(self, tags: list[str] | set[str] | None) -> bool:
        """Return True if content with these condition tags should be kept.

        MadCap treats comma-separated tags on content as OR: keep the content if
        *any* tag is positively selected (in the include set when present, and
        not in the exclude set).
        """
        tag_set = {t.strip() for t in (tags or []) if t and t.strip()}
        if not tag_set:
            return True
        return any(self._tag_selected(t) for t in tag_set)

    def _tag_selected(self, tag: str) -> bool:
        if tag in self.exclude:
            return False
        if self.include and tag not in self.include:
            return False
        return True


def _parse_tag_list(body: str) -> set[str]:
    parts = _TAG_SPLIT.split(body.strip())
    return {p.strip() for p in parts if p.strip()}


def parse_conditions_attr(value: str | None) -> list[str]:
    if not value:
        return []
    # Comma-separated condition tags
    return [p.strip() for p in value.split(",") if p.strip()]
