"""Probe: does QPdfWriter.setResolution(96) cap embedded image pixel data?

Creates a 3000px-wide source image, embeds it at width=600 logical px via the
real write_pdf(), then reports the pixel dimensions of the embedded XObject.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QColor, QImage, QPainter

from lab_notebook.report_export import ensure_pdf_app, write_pdf

OUT = Path(__file__).parent / "_dpi_out"
OUT.mkdir(exist_ok=True)


def make_source(width: int, height: int) -> Path:
    ensure_pdf_app()
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QColor("black"))
    # Fine 1px hairlines: only survive if full resolution is retained.
    for x in range(0, width, 4):
        painter.drawLine(x, 0, x, height)
    painter.end()
    path = OUT / f"src-{width}x{height}.png"
    image.save(str(path), "PNG")
    return path


def embedded_images(pdf_path: Path) -> list[tuple[int, int]]:
    from pypdf import PdfReader

    sizes: list[tuple[int, int]] = []
    reader = PdfReader(str(pdf_path))
    for page in reader.pages:
        resources = page.get("/Resources")
        if resources is None:
            continue
        xobjects = resources.get_object().get("/XObject")
        if xobjects is None:
            continue
        for obj in xobjects.get_object().values():
            entry = obj.get_object()
            if entry.get("/Subtype") == "/Image":
                sizes.append((int(entry.get("/Width", 0)), int(entry.get("/Height", 0))))
    return sizes


def main() -> None:
    src = make_source(3000, 2000)
    print(f"source: {src.name} -> 3000x2000")

    html = (
        "<html><body>"
        f"<img src='{src.resolve().as_uri()}' width='600' "
        "style='width:600px;max-width:100%;height:auto;'>"
        "</body></html>"
    )
    pdf = OUT / "probe.pdf"
    write_pdf(html, pdf)
    print(f"pdf size: {pdf.stat().st_size} bytes")
    print(f"embedded XObject dims: {embedded_images(pdf)}")


if __name__ == "__main__":
    main()
