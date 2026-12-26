"""Smoke test 1: OCR engine x preprocessing.
Metric: 'value recall' = fraction of ground-truth key values (invoice no, subtotal, tax,
total, line amounts) that appear in the OCR text after normalisation. Plus seconds/page."""
import io, json, re, sys, time
from pathlib import Path
import cv2, numpy as np, pymupdf, pytesseract
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

DS = Path("research/ds"); KAT = Path("research/data_public/katanaml")
rapid = RapidOCR()

def load_img(p: Path) -> np.ndarray:
    if p.suffix == ".pdf":
        pix = pymupdf.open(p)[0].get_pixmap(dpi=200)
        return cv2.imdecode(np.frombuffer(pix.tobytes("png"), np.uint8), cv2.IMREAD_GRAYSCALE)
    return np.array(Image.open(p).convert("L"))

def preprocess(g: np.ndarray) -> np.ndarray:
    h, w = g.shape
    if max(h, w) < 2000:  # upscale small scans
        s = 2000 / max(h, w); g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    g = cv2.medianBlur(g, 3)                                   # salt & pepper
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)  # contrast
    # deskew via min-area-rect of dark pixels
    thr = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    pts = np.column_stack(np.where(thr > 0))
    if len(pts) > 100:
        ang = cv2.minAreaRect(pts[:, ::-1].astype(np.float32))[-1]
        ang = ang - 90 if ang > 45 else ang
        if 0.3 < abs(ang) < 10:
            M = cv2.getRotationMatrix2D((g.shape[1] / 2, g.shape[0] / 2), ang, 1)
            g = cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), flags=cv2.INTER_CUBIC, borderValue=255)
    return g

def ocr_tess(g): return pytesseract.image_to_string(g, config="--oem 1 --psm 6")
def ocr_rapid(g):
    res, _ = rapid(g)
    if not res: return ""
    # rebuild lines by y
    res = sorted(res, key=lambda r: (round(r[0][0][1] / 15), r[0][0][0]))
    return "\n".join(r[1] for r in res)

norm = lambda s: re.sub(r"[\s,$€£]|BDT", "", str(s)).lower()

def truth_values(entry):
    inv = entry["invoices"][0]
    vals = [inv["invoice_number"], f'{inv["subtotal"]:.2f}', f'{inv["tax"]:.2f}', f'{inv["total"]:.2f}']
    vals += [f'{li["amount"]:.2f}' for li in inv["line_items"]]
    return [norm(v) for v in vals]

def kat_values(p):
    gt = json.loads(p.read_text())["gt_parse"]
    vals = [gt["header"]["invoice_no"], gt["summary"]["total_gross_worth"], gt["summary"]["total_vat"]]
    vals += [i["item_net_worth"] for i in gt["items"] if "item_net_worth" in i]
    return [norm(v) for v in vals]

def run():
    labels = json.loads((DS / "labels.json").read_text())
    cases = [(DS / k, truth_values(v), v.get("quality")) for k, v in labels.items() if k.startswith("scanned/")]
    cases += [(p.with_suffix(".png"), kat_values(p), "katanaml") for p in sorted(KAT.glob("*.json"))[:20]]
    results = {}
    for eng_name, eng in [("tesseract", ocr_tess), ("rapidocr", ocr_rapid)]:
        for pre in [False, True]:
            key = f"{eng_name}{'+prep' if pre else ''}"
            per_q, t_all = {}, []
            for path, vals, q in cases:
                g = load_img(path)
                t = time.perf_counter()
                txt = eng(preprocess(g) if pre else g)
                t_all.append(time.perf_counter() - t)
                nt = norm(txt)
                rec = sum(v in nt for v in vals) / len(vals)
                per_q.setdefault(q, []).append(rec)
            results[key] = {q: round(float(np.mean(v)), 3) for q, v in per_q.items()}
            results[key]["sec_per_page"] = round(float(np.mean(t_all)), 2)
            print(key, results[key], flush=True)
    Path("research/results_ocr.json").write_text(json.dumps(results, indent=2))

if __name__ == "__main__":
    run()
