"""A sharp copy of a textbook figure, for cutting out: the figure's tight box rendered again from the chapter's PDF at a
higher resolution than the page images (which are rendered ``RENDER_WIDTH_PX`` wide, so a small figure is a hundred
pixels across). The crop a learner is shown is unchanged; only the cut-out traces this copy.

A vector drawing in the PDF comes out crisp at any size; an embedded picture comes out at up to its own resolution.
"""

from __future__ import annotations

from pathlib import Path

import pypdfium2

from visual_draw.boxes import Box, tight_box

SIDE_PX = 1400
"""The sharp copy's longer side, at most: what the tracer works at."""
MAX_SCALE = 12.0
"""Pixels per PDF point, at most (a tiny figure is not rendered bigger than this)."""


def sharp_picture(pdf: Path, pdf_page: int, box: Box, out: Path) -> Path | None:
    """Render the figure's tight box (page reader's 0-1000 box) of ``pdf_page`` (1-based) to ``out``; None when the
    PDF or the page is not there."""
    if not pdf.is_file():
        return None
    document = pypdfium2.PdfDocument(pdf)
    try:
        if not 1 <= pdf_page <= len(document):
            return None
        page = document[pdf_page - 1]
        width, height = page.get_size()
        ymin, xmin, ymax, xmax = tight_box(box)
        left, right = xmin / 1000 * width, xmax / 1000 * width
        top, bottom = ymin / 1000 * height, ymax / 1000 * height
        side = max(right - left, bottom - top)
        if side <= 0:
            return None
        scale = min(MAX_SCALE, SIDE_PX / side)
        # crop is (left, bottom, right, top) margins in points, cut from each side of the page
        image = page.render(scale=scale, crop=(left, height - bottom, width - right, top)).to_pil()
        image.convert("RGB").save(out)
        return out
    finally:
        document.close()
