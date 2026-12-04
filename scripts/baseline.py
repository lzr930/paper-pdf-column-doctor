"""Baseline: a naive extractor, to show what the pipeline adds.

Uses pdfminer's default extract_text (draw order, no bands, no columns,
no evidence) and produces the same result.json shape. It is expected to
fail several audits; the comparison documents the pipeline's value.

    python scripts/baseline.py --input examples/demo-case/input \
        --work .t/baseline [--backend pdfminer|none]
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import matlib  # noqa: E402
import pdflib  # noqa: E402
import pdfaudit  # noqa: E402
from run_all import discover, restore_pdf, output_contract_fields  # noqa: E402


def run_baseline(input_dir, work_dir, out_dir):
    matlib.ensure_dir(work_dir)
    matlib.ensure_dir(out_dir)
    found, missing = discover(input_dir)
    if missing:
        print("ERROR: input missing: %s" % ", ".join(missing))
        return 2
    case = matlib.read_json(found["case"])
    contract = output_contract_fields(case)
    pdf_path = restore_pdf(found, work_dir)

    # naive path: default pdfminer extract_text, one blob per page, no
    # ordering, no bands, no evidence
    try:
        from pdfminer.high_level import extract_text
        raw = extract_text(pdf_path)
        backend = {"name": "pdfminer.six (naive extract_text)",
                   "version": pdflib._pdfminer_version(), "mode": "plain"}
    except Exception as exc:  # noqa: BLE001
        raw = ""
        backend = {"name": "none", "version": None, "mode": "plain"}
        print("no backend: %s" % exc)

    page_chunks = raw.split("\f") if raw else []
    blocks = []
    for i, chunk in enumerate(page_chunks, 1):
        text = " ".join(chunk.split())
        if text:
            blocks.append({"id": "p%02d-b01" % i, "page": i, "bbox": None,
                           "band": "body", "text": text,
                           "raw_lines": [ln for ln in chunk.splitlines()
                                         if ln.strip()],
                           "kind": "body", "col": None,
                           "continuation_to": None,
                           "hyphen_repairs": 0})
    order = {str(i): [b["id"] for b in blocks if b["page"] == i]
             for i in range(1, len(page_chunks) + 1)}

    matlib.write_text(os.path.join(out_dir, "extraction.txt"),
                      "".join("=== page %d ===\n%s\n" % (
                          i, "\n".join(ln for ln in chunk.splitlines()
                                       if ln.strip()))
                          for i, chunk in enumerate(page_chunks, 1)))
    matlib.write_json(os.path.join(out_dir, "blocks.json"),
                      {"backend": backend, "pages": [], "layouts": {},
                       "blocks": blocks, "order": order})
    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": "success",  # naive extractors always claim success
        "backend": backend,
        "pages": len(page_chunks),
        "output_contract": contract,
        "title": None,
        "abstract": None,
        "sections": [],
        "captions": [],
        "references": [],
        "full_text": raw,
        "reading_order": order,
        "uncertainty": [],  # ...and report no gaps
        "sources": {"extraction": "extract_text (draw order)"},
    }
    diagnosis = {"backend": backend, "pages": [{"page": i, "blocks": 1}
                                               for i in range(1, len(page_chunks) + 1)],
                 "layouts": {}, "bands": {}, "plain_mode": True,
                 "accounting": None, "continuations": []}
    matlib.write_json(os.path.join(out_dir, "diagnosis.json"), diagnosis)
    qa = pdfaudit.run_audit(case=case, result=result, blocks=blocks,
                            order=order, diagnosis=diagnosis,
                            out_dir=out_dir, input_dir=input_dir,
                            extraction_path=os.path.join(out_dir, "extraction.txt"))
    result["qa"] = {"audit_total": qa["audit_total"],
                    "audit_errors": qa["audit_errors"],
                    "audit_warnings": qa["audit_warnings"]}
    matlib.write_json(os.path.join(out_dir, "result.json"), result)
    matlib.write_json(os.path.join(out_dir, "qa-report.json"), qa)

    print("baseline: %d blocks, audit %d/%d failed checks:"
          % (len(blocks), qa["audit_total"] - qa["audit_errors"], qa["audit_total"]))
    for r in qa["audit_rows"]:
        if not r["ok"]:
            print("  FAIL %s - %s" % (r["name"], r["detail"][:60]))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.path.join(ROOT, "examples/demo-case/input"))
    ap.add_argument("--work", default=os.path.join(ROOT, ".t", "baseline", "work"))
    ap.add_argument("--out", default=os.path.join(ROOT, ".t", "baseline", "out"))
    args = ap.parse_args()
    return run_baseline(args.input, args.work, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
