"""Table stylesheet <link> discovery for HTML5 topic heads."""

from __future__ import annotations

from pathlib import Path

from flare_builder.html_site import _table_styles_for_topic


def test_fallback_to_source_when_all_tables_conditioned_out(tmp_path: Path) -> None:
    """DoNotPublish-only topics still get the orphaned tablestyle link."""
    topic = tmp_path / "upgrade-installation.htm"
    topic.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<html xmlns:MadCap="http://www.madcapsoftware.com/Schemas/MadCap.xsd">
    <head>
        <link href="../../Resources/TableStyles/NoteTable_Yellow_DoNotEdit.css" rel="stylesheet" MadCap:stylesheetType="table" />
    </head>
    <body>
        <h1>Upgrade</h1>
        <table style="mc-table-style: url('../../Resources/TableStyles/NoteTable_Yellow_DoNotEdit.css');" MadCap:conditions="CommonConditions_DoNotEdit.DoNotPublish"></table>
    </body>
</html>
""",
        encoding="utf-8",
    )
    body_html = "<h1>Upgrade</h1>\n<p>Table was conditioned out.</p>"
    styles = _table_styles_for_topic(topic, body_html)
    assert styles == ["notetable_yellow_donotedit.css"]


def test_conditioned_out_style_omitted_when_live_table_remains(tmp_path: Path) -> None:
    """Surviving tables win; DoNotPublish-only styles are not linked."""
    topic = tmp_path / "fed-auth.htm"
    topic.write_text(
        """<html><head>
<link href="../../Resources/TableStyles/NoteTable_Yellow_DoNotEdit.css" rel="stylesheet" MadCap:stylesheetType="table" />
<link href="../../Resources/TableStyles/RuledTableWithHeading_DoNotEdit.css" rel="stylesheet" MadCap:stylesheetType="table" />
</head><body>
<table style="mc-table-style: url('../../Resources/TableStyles/NoteTable_Yellow_DoNotEdit.css');"></table>
<table style="mc-table-style: url('../../Resources/TableStyles/RuledTableWithHeading_DoNotEdit.css');" MadCap:conditions="CommonConditions_DoNotEdit.DoNotPublish"></table>
</body></html>
""",
        encoding="utf-8",
    )
    body_html = (
        "<table style=\"mc-table-style: url('../../resources/tablestyles/"
        "notetable_yellow_donotedit.css');\"></table>"
    )
    styles = _table_styles_for_topic(topic, body_html)
    assert styles == ["notetable_yellow_donotedit.css"]


def test_emitted_body_styles_are_used_directly(tmp_path: Path) -> None:
    topic = tmp_path / "topic.htm"
    topic.write_text("<html><head></head><body></body></html>", encoding="utf-8")
    body_html = (
        "<table style=\"mc-table-style: url('../Resources/TableStyles/"
        "OtherTable_DoNotEdit.css');\"></table>"
    )
    styles = _table_styles_for_topic(topic, body_html)
    assert styles == ["othertable_donotedit.css"]
