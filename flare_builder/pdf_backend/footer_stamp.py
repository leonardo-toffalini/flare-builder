"""Stamp Flare-like FooterTable onto a Playwright PDF.

Playwright's header/footer templates only lay out reliably when left/right
``page.pdf`` margins are set — but those margins shrink fonts. We therefore
reserve the bottom band with ``@page`` margins (no font shrink) and draw the
footer afterwards at Flare's coordinates (~1in side inset, ~y=757 on A4).
"""

from __future__ import annotations

from pathlib import Path


def stamp_rn_footer(
    pdf_path: Path,
    *,
    product_line: str,
    guide: str,
) -> None:
    import fitz

    doc = fitz.open(pdf_path)
    try:
        for i in range(doc.page_count):
            page = doc[i]
            w, h = page.mediabox.width, page.mediabox.height
            # Match Output_exact ReleaseNotes footer placement
            right_inset = 72.0
            rule_x = w - right_inset - 28.0
            text_right = rule_x - 10.0
            page_num_x = rule_x + 8.0
            y0 = h - 84.5  # ≈757 on A4 (841.9)

            color = (106 / 255, 106 / 255, 106 / 255)  # #6a6a6a
            blue = (10 / 255, 150 / 255, 209 / 255)  # #0a96d1

            page.draw_line(
                fitz.Point(rule_x, y0 - 2),
                fitz.Point(rule_x, y0 + 22),
                color=blue,
                width=1.0,
            )

            # Right-aligned product / guide
            for text, y in ((product_line, y0 + 8), (guide, y0 + 20)):
                tw = fitz.get_text_length(text, fontname="helv", fontsize=8)
                page.insert_text(
                    fitz.Point(text_right - tw, y),
                    text,
                    fontname="helv",
                    fontsize=8,
                    color=color,
                )

            page_label = str(i + 1)
            page.insert_text(
                fitz.Point(page_num_x, y0 + 14),
                page_label,
                fontname="hebo",
                fontsize=9,
                color=color,
            )

        tmp = pdf_path.with_suffix(".stamped.pdf")
        doc.save(tmp, deflate=True)
    finally:
        doc.close()
    tmp.replace(pdf_path)
