"""OCR with a confidence-gated cascade (chosen from smoke tests, see docs/RESEARCH.md):

1. Tesseract (LSTM, psm 6) on the raw page            ~0.15 s/page, excellent on clean scans
2. If mean word confidence < threshold or too few words -> image clean-up
   (upscale, median denoise, CLAHE contrast, deskew) + RapidOCR (PP-OCR ONNX)
   which is ~4x slower but far more robust on poor scans (hard-scan value recall 0.71 vs 0.28).
3. Keep whichever result has more recognised text-confidence mass.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

log = logging.getLogger(__name__)


@dataclass
class OcrResult:
    text: str
    confidence: float  # 0..100
    method: str
    words: int


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY if img.shape[2] == 3 else cv2.COLOR_RGBA2GRAY)
    return img


def preprocess(g: np.ndarray) -> np.ndarray:
    """Clean-up for poor-quality scans: upscale, denoise, contrast, deskew."""
    g = to_gray(g)
    h, w = g.shape
    if max(h, w) < 2000:
        s = 2000 / max(h, w)
        g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    g = cv2.medianBlur(g, 3)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    thr = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    pts = np.column_stack(np.where(thr > 0))
    if len(pts) > 100:
        ang = cv2.minAreaRect(pts[:, ::-1].astype(np.float32))[-1]
        ang = ang - 90 if ang > 45 else ang
        if 0.3 < abs(ang) < 10:
            m = cv2.getRotationMatrix2D((g.shape[1] / 2, g.shape[0] / 2), ang, 1)
            g = cv2.warpAffine(g, m, (g.shape[1], g.shape[0]), flags=cv2.INTER_CUBIC, borderValue=255)
    return g


def tesseract(g: np.ndarray) -> OcrResult:
    import pytesseract
    from pytesseract import Output

    d = pytesseract.image_to_data(g, config="--oem 1 --psm 6", output_type=Output.DICT)
    lines: dict[tuple, list[tuple[int, int, int, str]]] = {}
    confs = []
    for i, word in enumerate(d["text"]):
        c = float(d["conf"][i])
        if not word.strip() or c < 0:
            continue
        confs.append(c)
        lines.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(
            (d["left"][i], d["width"][i], d["height"][i], word))
    text = "\n".join(join_with_columns(ws) for ws in lines.values())
    return OcrResult(text, float(np.mean(confs)) if confs else 0.0, "tesseract", len(confs))


def join_with_columns(words: list[tuple[int, int, int, str]]) -> str:
    """Join words of one visual line, but keep wide horizontal gaps as a column separator
    ('   |   '). Without this, side-by-side blocks such as 'Seller: ... Client: ...' are
    merged into one string and the supplier/customer names become inseparable."""
    words = sorted(words)
    out = ""
    prev_end = None
    for left, width, height, w in words:
        if prev_end is not None:
            gap = left - prev_end
            char_w = max(height * 0.55, 4)
            out += "   |   " if gap > 3.5 * char_w else " "
        out += w
        prev_end = left + width
    return out


@lru_cache(maxsize=1)
def _rapid():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def rapidocr(g: np.ndarray) -> OcrResult:
    res, _ = _rapid()(g)
    if not res:
        return OcrResult("", 0.0, "rapidocr", 0)
    # group boxes into lines by vertical centre, then left-to-right
    boxes = []
    for box, txt, conf in res:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append(((min(ys) + max(ys)) / 2, min(xs), max(ys) - min(ys), txt, float(conf), max(xs) - min(xs)))
    boxes.sort()
    lines, cur, cur_y = [], [], None
    for yc, x, h, txt, _conf, w in boxes:
        item = (int(x), int(w), int(h), txt)
        if cur_y is None or abs(yc - cur_y) <= max(h, 8) * 0.6:
            cur.append(item); cur_y = yc if cur_y is None else (cur_y + yc) / 2
        else:
            lines.append(join_with_columns(cur)); cur, cur_y = [item], yc
    if cur:
        lines.append(join_with_columns(cur))
    confs = [b[4] for b in boxes]
    return OcrResult("\n".join(lines), float(np.mean(confs)) * 100, "rapidocr", sum(len(b[3].split()) for b in boxes))


_CONFUSE = str.maketrans({"O": "0", "o": "0", "S": "5", "s": "5", "l": "1", "I": "1", "|": "1", "B": "8", "Z": "2"})
# money-shaped token: starts with a digit, ends in a 2-digit decimal part, may contain confusable letters
_MONEYISH = re.compile(r"(?<![A-Za-z])(\d[\dOoSsIlBZ,]*[.,][\dOoSsIlBZ]{2})(?![A-Za-z\d])")


def fix_numeric_confusions(text: str) -> str:
    """OCR often reads 5->S, 0->O, 1->l in amounts ('27S.00'). Only tokens that already look
    like an amount (leading digit + 2 decimals) are repaired, so words are never touched."""
    def rep(m):
        tok = m.group(1)
        return tok.translate(_CONFUSE) if sum(c.isdigit() for c in tok) >= 2 else tok
    # a thousands separator misread as ';' ("1;492.04") only when followed by 3 digits + decimals
    text = re.sub(r"(?<=\d);(?=\d{3}[.,]\d{2}\b)", ",", text)
    return _MONEYISH.sub(rep, text)


_ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def _upright(g: np.ndarray) -> np.ndarray | None:
    """The page turned upright if Tesseract's orientation detector is confident it is rotated
    (90/180/270 degrees), else None. Best effort: any failure means 'leave it as it is'."""
    try:
        import pytesseract
        osd = pytesseract.image_to_osd(g, config="--psm 0")
        angle = int(re.search(r"Rotate:\s*(\d+)", osd).group(1))
        conf = float(re.search(r"Orientation confidence:\s*([\d.]+)", osd).group(1))
    except Exception:
        return None
    if angle not in _ROTATE or conf < 1.5:
        return None
    return cv2.rotate(g, _ROTATE[angle])


def ocr_image(img: np.ndarray, conf_threshold: float = 80.0, min_words: int = 15) -> OcrResult:
    r = _ocr_image(img, conf_threshold, min_words)
    r.text = fix_numeric_confusions(r.text)
    return r


def _ocr_image(img: np.ndarray, conf_threshold: float = 80.0, min_words: int = 15) -> OcrResult:
    g = to_gray(img)
    try:
        first = tesseract(g)
    except Exception as e:  # tesseract binary missing / crashed on weird image
        log.warning("tesseract failed: %s", e)
        first = OcrResult("", 0.0, "tesseract", 0)
    if first.confidence >= conf_threshold and first.words >= min_words:
        return first
    # a weak read may be a page scanned sideways or upside down: ask Tesseract's orientation
    # detector and keep the rotated read only if it is clearly better
    rot = _upright(g)
    if rot is not None:
        try:
            alt = tesseract(rot)
            # judged on confidence: a sideways page yields many junk 'words' at low confidence
            # (word counts differ between Tesseract builds, so a clearly confident read also qualifies)
            if alt.confidence >= first.confidence + 15 and (alt.words >= 0.3 * first.words or alt.confidence >= conf_threshold):
                g, first = rot, alt
                if first.confidence >= conf_threshold and first.words >= min_words:
                    return first
        except Exception as e:
            log.warning("tesseract failed on the rotated page: %s", e)
    try:
        second = rapidocr(preprocess(g))
    except Exception as e:
        log.warning("rapidocr failed: %s", e)
        return first
    # choose by "confidence mass" so a tiny but confident result doesn't win over a full page
    return second if second.words * second.confidence >= first.words * first.confidence else first
