import json, time, numpy as np, pytesseract, sys
sys.path.insert(0, "research")
from smoke_ocr import load_img, preprocess, ocr_rapid, truth_values, kat_values, norm, DS, KAT
from pytesseract import Output
labels = json.loads((DS/"labels.json").read_text())
cases = [(DS/k, truth_values(v), v.get("quality")) for k,v in labels.items() if k.startswith("scanned/")]
cases += [(p.with_suffix(".png"), kat_values(p), "katanaml") for p in sorted(KAT.glob("*.json"))[:20]]
def tess_conf(g):
    d = pytesseract.image_to_data(g, config="--oem 1 --psm 6", output_type=Output.DICT)
    words = [(w, float(c)) for w, c in zip(d["text"], d["conf"]) if w.strip() and float(c) >= 0]
    txt = pytesseract.image_to_string(g, config="--oem 1 --psm 6")
    return txt, (np.mean([c for _, c in words]) if words else 0), len(words)
for TH in [70, 80, 85]:
    per, ts, fb = {}, [], 0
    for path, vals, q in cases:
        g = load_img(path); t = time.perf_counter()
        txt, conf, n = tess_conf(g)
        if conf < TH or n < 15:
            fb += 1; txt = ocr_rapid(preprocess(g))
        ts.append(time.perf_counter()-t)
        per.setdefault(q, []).append(sum(v in norm(txt) for v in vals)/len(vals))
    print(f"TH={TH}", {q: round(float(np.mean(v)),3) for q,v in per.items()}, "fallback", fb, "/", len(cases), "sec", round(float(np.mean(ts)),2))
# show confidence per quality
for path, vals, q in cases[:9]:
    _, c, n = tess_conf(load_img(path)); print(q, path.name, round(c,1), n)
