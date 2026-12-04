"""PDF extraction backends with honest capability reporting.

Probe order (first hit wins):
  1. pdfminer.six   - layout mode: text lines with bounding boxes (best)
  2. pdftotext CLI  - bbox mode via -bbox, or plain mode as fallback
  3. pypdf          - plain text only (no coordinates)
  4. raw strings    - last resort, status will be partial

Every backend yields the same record shape:

    {"name": ..., "version": ..., "mode": "layout"|"bbox"|"plain",
     "pages": [{"page": int, "mediabox": [..], "lines":
                [{"text": str, "bbox": [x0, y0, x1, y1] or None}]}]}

`mode` drives downstream behaviour: layout/bbox enable real column
detection; plain mode falls back to draw-order grouping and must record
that reading order could not be verified.
"""

import importlib
import json
import os
import re
import shutil
import subprocess


def _pdfminer_version():
    try:
        import pdfminer
        return getattr(pdfminer, "__version__", "unknown")
    except Exception:
        return "unknown"


def _extract_pdfminer(pdf_path):
    """pdfminer.six with layout analysis: per-page text lines + bboxes."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextLine, LTTextContainer

    pages = []
    for page in extract_pages(pdf_path):
        lines = []

        def walk(obj):
            if isinstance(obj, LTTextLine):
                text = obj.get_text().rstrip("\n")
                if text.strip():
                    sizes = [c.size for c in obj if hasattr(c, "size")]
                    lines.append({"text": text,
                                  "bbox": [round(obj.x0, 1), round(obj.y0, 1),
                                           round(obj.x1, 1), round(obj.y1, 1)],
                                  "font_size": round(max(sizes), 1) if sizes else None})
            elif hasattr(obj, "__iter__"):
                for child in obj:
                    walk(child)

        walk(page)
        mb = page.bbox
        pages.append({"page": len(pages) + 1,
                      "mediabox": [round(mb[0], 1), round(mb[1], 1),
                                   round(mb[2], 1), round(mb[3], 1)],
                      "lines": lines})
    return {"name": "pdfminer.six", "version": _pdfminer_version(),
            "mode": "layout", "pages": pages}


def _extract_pdftotext(pdf_path):
    """pdftotext (poppler): bbox mode first, plain text as fallback."""
    exe = shutil.which("pdftotext")
    if not exe:
        raise FileNotFoundError("pdftotext")
    version = subprocess_run_text([exe, "-v"]).splitlines()[0].strip()

    bbox_out = os.path.splitext(pdf_path)[0] + ".bbox.html"
    rec = subprocess_run_text([exe, "-bbox", "-enc", "UTF-8",
                               pdf_path, bbox_out], check=False)
    html = None
    if os.path.isfile(bbox_out):
        with open(bbox_out, encoding="utf-8", errors="replace") as h:
            html = h.read()
        os.remove(bbox_out)
    if html and "<word" in html:
        pages = parse_bbox_html(html)
        if pages:
            return {"name": "pdftotext", "version": version,
                    "mode": "bbox", "pages": pages}
    txt_out = os.path.splitext(pdf_path)[0] + ".plain.txt"
    subprocess_run_text([exe, "-enc", "UTF-8", pdf_path, txt_out], check=True)
    with open(txt_out, encoding="utf-8", errors="replace") as h:
        raw = h.read()
    os.remove(txt_out)
    pages = []
    for chunk in re.split(r"\f", raw):
        lines = [{"text": ln, "bbox": None}
                 for ln in chunk.splitlines() if ln.strip()]
        if lines:
            pages.append({"page": len(pages) + 1, "mediabox": None,
                          "lines": lines})
    return {"name": "pdftotext", "version": version,
            "mode": "plain", "pages": pages}


def parse_bbox_html(html):
    """Minimal parse of pdftotext -bbox output into per-page lines.

    Words are grouped into pseudo-lines by rounded min-y per column pass;
    good enough for band separation, but line merging is coarser than
    pdfminer, so mode stays "bbox" (weaker contract than "layout").
    """
    pages = []
    for pm in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>',
                          html, re.S):
        w, hgt = float(pm.group(1)), float(pm.group(2))
        words = []
        for wm in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" '
                              r'xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>',
                              pm.group(3), re.S):
            x0, y0 = float(wm.group(1)), float(wm.group(2))
            x1, y1 = float(wm.group(3)), float(wm.group(4))
            words.append((y0, x0, x1, y1, wm.group(5)))
        # group words into lines by y0 bucket (1.5pt tolerance)
        words.sort(key=lambda t: (round(t[0] / 1.5), t[1]))
        lines, cur, cur_y = [], [], None
        for y0, x0, x1, y1, txt in words:
            if cur_y is None or abs(y0 - cur_y) <= 1.5:
                cur.append((x0, x1, txt))
                cur_y = y0 if cur_y is None else cur_y
            else:
                lines.append(_word_line(cur, y0))
                cur, cur_y = [(x0, x1, txt)], y0
        if cur:
            lines.append(_word_line(cur, cur_y))
        pages.append({"page": len(pages) + 1,
                      "mediabox": [0.0, 0.0, round(w, 1), round(hgt, 1)],
                      "lines": [ln for ln in lines if ln]})
    return pages


def _word_line(words, y):
    words.sort(key=lambda t: t[0])
    text = _join_words([t[2] for t in words])
    if not text.strip():
        return None
    return {"text": text,
            "bbox": [round(words[0][0], 1), round(y, 1),
                     round(words[-1][1], 1), round(y + 10.0, 1)]}


def _join_words(words):
    out = ""
    for w in words:
        if out and not out.endswith("-") and re.match(r"^[\w(]", w) \
                and re.search(r"[\w,.]$", out):
            out += " " + w
        else:
            out += w
    return out


def _extract_pypdf(pdf_path):
    mod = None
    for name in ("pypdf", "PyPDF2"):
        try:
            mod = importlib.import_module(name)
            break
        except Exception:
            continue
    if mod is None:
        raise FileNotFoundError("pypdf")
    reader = mod.PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages, 1):
        try:
            raw = page.extract_text() or ""
        except Exception:
            raw = ""
        lines = [{"text": ln, "bbox": None}
                 for ln in raw.splitlines() if ln.strip()]
        mb = getattr(page, "mediabox", None)
        box = [float(mb[0]), float(mb[1]), float(mb[2]), float(mb[3])] if mb else None
        pages.append({"page": i, "mediabox": box, "lines": lines})
    ver = getattr(mod, "__version__", "unknown")
    return {"name": type(mod).__module__.split(".")[0], "version": ver,
            "mode": "plain", "pages": pages}


def subprocess_run_text(argv, check=True):
    env = dict(os.environ)
    env["SOURCE_DATE_EPOCH"] = "946684800"
    proc = subprocess.run(argv, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=120, env=env)
    if check and proc.returncode != 0:
        raise RuntimeError("%s exited %d: %s" % (argv[0], proc.returncode,
                                                 proc.stderr[:200]))
    return proc.stdout + proc.stderr


def probe(pdf_path):
    """Return (record, candidates) where candidates list probe attempts."""
    attempts = []
    backends = [_extract_pdfminer, _extract_pdftotext, _extract_pypdf]
    for fn in backends:
        try:
            rec = fn(pdf_path)
            attempts.append({"backend": fn.__name__, "ok": True})
            return rec, attempts
        except Exception as exc:  # noqa: BLE001 - probe must never crash
            attempts.append({"backend": fn.__name__, "ok": False,
                             "error": "%s: %s" % (type(exc).__name__, exc)})
    return None, attempts


def dump_extraction(rec, path):
    """Write the raw line-level extraction (per page) for audit replay."""
    out = []
    for page in rec["pages"]:
        out.append("=== page %d ===" % page["page"])
        for ln in page["lines"]:
            out.append(ln["text"])
    with open(path, "w", encoding="utf-8", newline="\n") as h:
        h.write("\n".join(out) + "\n")
    return "\n".join(out)


def main():
    import sys
    if len(sys.argv) != 2:
        print("usage: python pdflib.py <pdf>")
        return 2
    rec, attempts = probe(sys.argv[1])
    if rec is None:
        print(json.dumps({"attempts": attempts, "ok": False}))
        return 1
    n_lines = sum(len(p["lines"]) for p in rec["pages"])
    print(json.dumps({"ok": True, "backend": rec["name"], "mode": rec["mode"],
                      "version": rec["version"], "pages": len(rec["pages"]),
                      "lines": n_lines, "attempts": attempts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
