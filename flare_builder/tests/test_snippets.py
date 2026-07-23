"""Snippet inlining and path retargeting (madbuild HTML5 body path)."""

from __future__ import annotations

from pathlib import Path

from flare_builder.conditions import ConditionFilter
from flare_builder.madbuild_body import emit_madbuild_body
from flare_builder.variables import VariableStore


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_snippet_block_inlines_and_retargets_image(tmp_path: Path) -> None:
    project = tmp_path
    snippet = _write(
        project / "Content" / "Guides" / "Guide" / "Snippets" / "note.flsnp",
        """<html><body>
<p><img src="img.png" alt="x" /></p>
</body></html>
""",
    )
    _write(snippet.parent / "img.png", "fake")
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<div>
    <MadCap:snippetBlock src="Snippets/note.flsnp" />
</div>
</body></html>
""",
    )
    body = emit_madbuild_body(
        topic,
        project,
        VariableStore(),
        ConditionFilter(include=frozenset(), exclude=frozenset()),
    )
    assert body is not None
    assert "MadCap:snippetBlock" not in body
    assert 'src="snippets/img.png"' in body or 'src="Snippets/img.png"' in body


def test_snippet_text_flattens_wrapping_paragraph(tmp_path: Path) -> None:
    project = tmp_path
    _write(
        project / "Content" / "Guides" / "Guide" / "Snippets" / "phrase.flsnp",
        """<html><body>
<p>inline phrase</p>
</body></html>
""",
    )
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>Before <MadCap:snippetText src="Snippets/phrase.flsnp" /> after.</p>
</body></html>
""",
    )
    body = emit_madbuild_body(
        topic,
        project,
        VariableStore(),
        ConditionFilter(include=frozenset(), exclude=frozenset()),
    )
    assert body is not None
    assert "MadCap:snippetText" not in body
    assert "Before inline phrase after." in body.replace("\n", " ")


def test_conditioned_snippet_dropped(tmp_path: Path) -> None:
    project = tmp_path
    _write(
        project / "Content" / "Guides" / "Guide" / "Snippets" / "secret.flsnp",
        """<html><body><p>secret</p></body></html>
""",
    )
    topic = _write(
        project / "Content" / "Guides" / "Guide" / "topic.htm",
        """<html><body>
<p>visible</p>
<MadCap:snippetBlock src="Snippets/secret.flsnp" MadCap:conditions="CommonConditions_DoNotEdit.DoNotPublish" />
</body></html>
""",
    )
    cond = ConditionFilter(
        include=frozenset(),
        exclude=frozenset({"CommonConditions_DoNotEdit.DoNotPublish"}),
    )
    body = emit_madbuild_body(topic, project, VariableStore(), cond)
    assert body is not None
    assert "visible" in body
    assert "secret" not in body
