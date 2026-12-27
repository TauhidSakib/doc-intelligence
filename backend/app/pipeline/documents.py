"""Turn any supported file into a list of PageText objects.

* Digital PDF pages  -> PyMuPDF text layer (fastest, exact; ~1-2 ms/page)
* Scanned PDF pages  -> render at ocr_dpi -> OCR cascade
  (decided per page, so mixed digital/scanned PDFs work)
* Images (PNG/JPG/TIFF, multi-frame TIFF) -> OCR cascade per frame
* Large PDFs: pages are OCR'd in a process pool, in chunks, so a 1000-page scan
  uses all cores and never holds more than one chunk of rendered images in memory.
"""
from __future__ import annotations

import io
import logging
import os
import re
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np

from .ocr import ocr_image

log = logging.getLogger(__name__)
MIN_TEXT_CHARS = 40  # fewer chars in the text layer => treat page as scanned


@dataclass
class PageText:
    page_no: int
    text: str
    method: str
    confidence: float | None = None
    label: str | None = None
    error: str | None = None


class CorruptDocument(ValueError):
    """Shown to the user as the reason a file failed: server file paths are scrubbed from it."""

    def __init__(self, msg: str = ""):
        super().__init__(re.sub(r"'?(?:/[\w.\-]+){2,}'?", "[file]", str(msg)))


def _text_direction(page) -> tuple[int, int]:
    """Dominant writing direction of the page's text as a unit vector in page space, snapped to
    90 degrees ((1, 0) = normal left-to-right), weighted by the number of characters."""
    votes: dict[tuple[int, int], int] = {}
    try:
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                d = (round(ln["dir"][0]), round(ln["dir"][1]))
                if abs(d[0]) + abs(d[1]) == 1:
                    votes[d] = votes.get(d, 0) + sum(len(sp["text"].strip()) for sp in ln["spans"])
    except Exception:
        return (1, 0)
    return max(votes, key=votes.get) if votes else (1, 0)


def layout_text(page) -> str:
    """Text layer rebuilt line by line from word boxes, keeping column gaps (see ocr.join_with_columns).
    PyMuPDF's default reading order can interleave side-by-side blocks."""
    from .ocr import join_with_columns

    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, wno
    if not words:
        return ""
    dx, dy = _text_direction(page)
    if (dx, dy) != (1, 0):  # sideways or upside-down text (rotated scans, /Rotate pages): read it the way it runs
        def turn(x, y):  # coordinates along the text direction and along the line-advance direction
            return x * dx + y * dy, -x * dy + y * dx
        out = []
        for w in words:
            (ax, ay), (bx, by) = turn(w[0], w[1]), turn(w[2], w[3])
            out.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by), *w[4:]))
        words = out
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines, cur, cur_y, cur_h = [], [], None, 0
    for x0, y0, x1, y1, w, *_ in words:
        yc, h = (y0 + y1) / 2, y1 - y0
        if cur_y is not None and abs(yc - cur_y) <= max(cur_h, h) * 0.5:
            cur.append((int(x0 * 4), int((x1 - x0) * 4), int(h * 4), w))
        else:
            if cur:
                lines.append(join_with_columns(cur))
            cur, cur_y, cur_h = [(int(x0 * 4), int((x1 - x0) * 4), int(h * 4), w)], yc, h
    if cur:
        lines.append(join_with_columns(cur))
    return "\n".join(lines)


def _ocr_pdf_page(args) -> PageText:
    path, idx, dpi, th, mw = args
    import pymupdf

    try:
        with pymupdf.open(path) as doc:
            pix = doc[idx].get_pixmap(dpi=_safe_dpi(doc[idx], dpi), colorspace=pymupdf.csGRAY)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        r = ocr_image(img, th, mw)
        return PageText(idx + 1, r.text, r.method, r.confidence)
    except Exception as e:  # one bad page must not kill a 1000-page job
        return PageText(idx + 1, "", "failed", 0.0, error=str(e)[:300])


def pdf_pages(path: str, dpi=200, conf_threshold=80.0, min_words=15, workers=4,
              progress: Callable[[int, int], None] | None = None) -> list[PageText]:
    import pymupdf

    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise CorruptDocument(f"cannot open PDF: {e}") from e
    if doc.needs_pass:
        raise CorruptDocument("PDF is password protected")
    n = doc.page_count
    if n == 0:
        raise CorruptDocument("PDF has no pages")
    results: dict[int, PageText] = {}
    need_ocr: list[int] = []
    for i in range(n):
        try:
            t = layout_text(doc[i])
        except Exception as e:
            log.warning("text layer failed on page %s: %s", i + 1, e)
            t = ""
        if len(t.strip()) >= MIN_TEXT_CHARS:
            results[i] = PageText(i + 1, t, "text_layer", 100.0)
        else:
            need_ocr.append(i)
    doc.close()
    done = len(results)
    if progress:
        progress(done, n)
    if need_ocr:
        args = [(path, i, dpi, conf_threshold, min_words) for i in need_ocr]
        if workers > 1 and len(args) > 1:
            with ProcessPoolExecutor(max_workers=min(workers, len(args), os.cpu_count() or 2)) as ex:
                for r in ex.map(_ocr_pdf_page, args, chunksize=4):
                    results[r.page_no - 1] = r
                    done += 1
                    if progress and done % 5 == 0:
                        progress(done, n)
        else:
            for a in args:
                r = _ocr_pdf_page(a)
                results[r.page_no - 1] = r
                done += 1
                if progress:
                    progress(done, n)
    return [results[i] for i in range(n)]


MAX_IMAGE_PIXELS = 100_000_000  # A4 at 600 dpi is ~35 MP; anything this big is not a scan


def _safe_dpi(page, dpi: int) -> int:
    """Lower the render dpi for absurdly large pages (PDF allows 200 x 200 in) so one page cannot
    allocate gigabytes; normal pages keep the requested dpi."""
    area_in2 = max(page.rect.width * page.rect.height / (72 * 72), 1e-6)
    if area_in2 * dpi * dpi <= MAX_IMAGE_PIXELS:
        return dpi
    return max(36, int((MAX_IMAGE_PIXELS / area_in2) ** 0.5))


def _open_image(data: bytes):
    from PIL import Image, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS  # decompression-bomb guard: a tiny file can claim a huge canvas
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > MAX_IMAGE_PIXELS:
            raise CorruptDocument(f"image is {im.width}x{im.height} px, above the {MAX_IMAGE_PIXELS // 1_000_000} MP safety limit")
        im.load()
    except Image.DecompressionBombError as e:
        raise CorruptDocument(f"image exceeds the pixel safety limit: {e}") from e
    except (UnidentifiedImageError, OSError) as e:
        raise CorruptDocument(f"cannot decode image: {e}") from e
    return im


def _gray(im) -> np.ndarray:
    """8-bit grayscale for OCR from any mode: transparency is flattened onto white (a transparent
    PNG would otherwise turn black), 16-bit images are scaled instead of clipped to white."""
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(im)  # honour phone-camera rotation
    if im.mode in ("I;16", "I;16B", "I;16L", "I;16N", "I"):
        a = np.asarray(im, dtype=np.float64)
        top = 65535.0 if a.max() > 255 else 255.0
        return np.clip(a / top * 255.0, 0, 255).astype(np.uint8)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    return np.array(im.convert("L"))


def _page_count(im) -> int:
    # only TIFF pages are document pages; the extra frames of an MPO JPEG (phone photos) or an
    # animated GIF/PNG are previews or animation, not more pages
    return getattr(im, "n_frames", 1) if (im.format or "").upper() == "TIFF" else 1


def image_frames(data: bytes) -> Iterator[np.ndarray]:
    im = _open_image(data)
    for frame in range(_page_count(im)):
        im.seek(frame)
        yield _gray(im.copy())


def image_frame(data: bytes, page_no: int) -> np.ndarray:
    """One page (1-based) without decoding the others (multi-page TIFFs can be large)."""
    im = _open_image(data)
    if not 1 <= page_no <= _page_count(im):
        raise CorruptDocument(f"page {page_no} out of range")
    im.seek(page_no - 1)
    return _gray(im.copy())


def image_pages(path: str, conf_threshold=80.0, min_words=15) -> list[PageText]:
    with open(path, "rb") as fh:
        data = fh.read()
    out = []
    for i, frame in enumerate(image_frames(data)):
        r = ocr_image(frame, conf_threshold, min_words)
        out.append(PageText(i + 1, r.text, r.method, r.confidence))
    if not out:
        raise CorruptDocument("image has no frames")
    return out


def reocr_page_strong(path: str, file_type: str, page_no: int, dpi: int = 200) -> PageText:
    """Second opinion for one page with the robust engine (clean-up + RapidOCR), used when the
    extracted numbers do not reconcile (e.g. Tesseract confidently skipped a table row)."""
    from .ocr import fix_numeric_confusions, preprocess, rapidocr

    if file_type == "pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            pix = doc[page_no - 1].get_pixmap(dpi=_safe_dpi(doc[page_no - 1], dpi), colorspace=pymupdf.csGRAY)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    else:
        with open(path, "rb") as fh:
            img = image_frame(fh.read(), page_no)
    r = rapidocr(preprocess(img))
    return PageText(page_no, fix_numeric_confusions(r.text), "rapidocr", r.confidence)


def page_png(path: str, file_type: str, page_no: int, max_side: int = 1400, color: bool = False) -> bytes:
    """Page render for vision models (grey, downscaled: enough for reading, cheap to send)
    and for the UI viewer (color=True)."""
    from PIL import Image
    if file_type == "pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            if color:
                pix = doc[page_no - 1].get_pixmap(dpi=_safe_dpi(doc[page_no - 1], 150), colorspace=pymupdf.csRGB, alpha=False)
                im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            else:
                pix = doc[page_no - 1].get_pixmap(dpi=_safe_dpi(doc[page_no - 1], 130), colorspace=pymupdf.csGRAY)
                im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    else:
        with open(path, "rb") as fh:
            im = Image.fromarray(image_frame(fh.read(), page_no))
    im.thumbnail((max_side, max_side))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()
