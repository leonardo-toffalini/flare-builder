from __future__ import annotations

from pathlib import Path


class PlaywrightPdfBackend:
    def render(
        self,
        html_path: Path,
        pdf_path: Path,
        *,
        header_template: str | None = None,
        footer_template: str | None = None,
        margin: dict[str, str] | None = None,
    ) -> None:
        from playwright.sync_api import sync_playwright

        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        uri = html_path.resolve().as_uri()
        margins = margin or {
            "top": "0",
            "bottom": "0",
            "left": "0",
            "right": "0",
        }
        use_chrome = bool(header_template or footer_template)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page()
                # Critical: Flare print styles live under @media print
                page.emulate_media(media="print")
                page.goto(uri, wait_until="networkidle")
                page.pdf(
                    path=str(pdf_path),
                    format="A4",
                    print_background=True,
                    display_header_footer=use_chrome,
                    header_template=header_template or "<span></span>",
                    footer_template=footer_template
                    or '<div style="font-size:8px;width:100%;"></div>',
                    margin=margins,
                )
            finally:
                browser.close()
