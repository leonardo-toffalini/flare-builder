from __future__ import annotations

from pathlib import Path
from typing import Protocol


class PdfBackend(Protocol):
    def render(self, html_path: Path, pdf_path: Path) -> None:
        """Convert an HTML file to PDF."""


def get_default_backend() -> PdfBackend:
    from flare_builder.pdf_backend.playwright_pdf import PlaywrightPdfBackend

    return PlaywrightPdfBackend()
