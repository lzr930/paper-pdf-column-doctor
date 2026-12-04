"""pdf-column-doctor main pipeline.

    python scripts/run_all.py --input <dir> --work <dir> --out <dir>
                              [--built-at <iso>] [--no-backend]

Steps: discover -> probe -> extract -> order -> structure -> evidence ->
assemble -> audit. Every artefact is written before the audit runs, so the
audit replays against the real files. All downstream checks are offline
replays: nothing needs a PDF backend once blocks.json exists.
"""

import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import matlib  # noqa: E402
import pdflib  # noqa: E402
import orderlib  # noqa: E402
import structlib  # noqa: E402
import pdfaudit  # noqa: E402

TERMINAL_PUNCT = orderlib.TERMINAL


def discover(input_dir):
    """Find case.json / task.md and the PDF (bundle .pdf.txt form allowed)."""
    found = {"case": None, "task": None, "pdf": None, "pdf_runtime": None}
    if not os.path.isdir(input_dir):
        return found, ["input_dir"]
    for base, dirs, names in os.walk(input_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in sorted(names):
            path = os.path.join(base, name)
            low = name.lower()
            if low == "case.json" and not found["case"]:
                found["case"] = path
            elif low == "task.md" and not found["task"]:
                found["task"] = path
            elif low.endswith(".pdf") and not found["pdf"]:
                found["pdf"] = path
                found["pdf_runtime"] = path
            elif low.endswith(".pdf.txt") and not found["pdf"]:
                found["pdf"] = path
                found["pdf_runtime"] = path[:-4]
    missing = [k for k in ("case", "pdf") if not found[k]]
    return found, missing


def restore_pdf(found, work_dir):
    """Copy the PDF to the work dir under its runtime name."""
    target = os.path.join(work_dir, os.path.basename(found["pdf_runtime"]))
    shutil.copyfile(found["pdf"], target)
    return target


def output_contract_fields(case):
    """Normalise output_contract: list of names or dict name->desc."""
    oc = case.get("output_contract") or {}
    if isinstance(oc, dict):
        return {k: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
                for k, v in oc.items()}
    if isinstance(oc, list):
        return {k: "" for k in oc}
    return {}


def fill_contract(fields, doc):
    """Fill every contract field from computed data or mark unreported.

    Known fields are filled from the pipeline; unknown fields are marked
    "unreported for this run" instead of being invented.
    """
    known = {
        "full_text": lambda d: d["full_text"],
        "reading_order": lambda d: d["reading_order"],
        "sections": lambda d: d["sections"],
        "captions": lambda d: d["captions"],
        "references": lambda d: d["references"],
        "title": lambda d: d["title"],
        "abstract": lambda d: d["abstract"],
    }
    out = {}
    for name in fields:
        if name in known:
            out[name] = known[name](doc)
        else:
            out[name] = "unreported for this run (field not computed by " \
                        "this skill; see uncertainty)"
    return out


def assemble_full_text(doc):
    """Markdown full text in reading order with per-block evidence tags."""
    lines = []
    for b in doc["blocks"]:
        if b["band"] == "body":
            tag = "[%s]" % b["id"]
            if b.get("continuation_to"):
                tag += " ->%s" % b["continuation_to"]
            prefix = ""
            if b["kind"] == "heading":
                prefix = "## "
            elif b["kind"] == "title":
                prefix = "# "
            lines.append("%s%s %s" % (prefix, tag, b["text"]))
        elif b["band"] == "header":
            lines.append("*[header %s] %s*" % (b["id"], b["text"]))
        elif b["band"] == "footer":
            lines.append("*[footer %s] %s*" % (b["id"], b["text"]))
    return "\n\n".join(lines)


def char_accounting(rec, blocks):
    """Every extracted line must land somewhere; nothing disappears."""
    raw_lines = [orderlib.norm(ln["text"])
                 for p in rec["pages"] for ln in p["lines"]
                 if orderlib.norm(ln["text"])]
    block_lines = []
    for b in blocks:
        for ln in b["raw_lines"]:
            block_lines.append(orderlib.norm(ln))
    from collections import Counter
    raw_c, blk_c = Counter(raw_lines), Counter(block_lines)
    missing = list((raw_c - blk_c).elements())
    extra = list((blk_c - raw_c).elements())
    total = sum(len(t) for t in raw_lines)
    placed = sum(len(t) for t in raw_lines if raw_c[t] <= blk_c.get(t, 0))
    return {"raw_lines": len(raw_lines), "block_lines": len(block_lines),
            "missing_lines": len(missing), "extra_lines": len(extra),
            "chars_raw": total,
            "chars_accounted_pct": round(100.0 * placed / total, 1) if total else 100.0,
            "missing_examples": missing[:5], "extra_examples": extra[:5]}


def run(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--built-at", default=None)
    ap.add_argument("--no-backend", action="store_true",
                    help="test hook: skip PDF extraction (audit-only mode)")
    args = ap.parse_args(argv)

    t0 = time.time()
    built_at = args.built_at or "1970-01-01T00:00:00Z"
    matlib.ensure_dir(args.work)
    matlib.ensure_dir(args.out)

    found, missing = discover(args.input)
    if missing:
        print("ERROR: input missing: %s" % ", ".join(missing))
        return 2
    case = matlib.read_json(found["case"])
    task_text = ""
    if found["task"] and os.path.isfile(found["task"]):
        task_text = matlib.read_text(found["task"])
    contract = output_contract_fields(case)

    pdf_path = restore_pdf(found, args.work)
    backend_attempts = []
    if args.no_backend:
        rec = None
    else:
        rec, backend_attempts = pdflib.probe(pdf_path)

    doc = {"pages": rec["pages"] if rec else [],
           "blocks": [], "order": {}, "layouts": {}, "pages_meta": [],
           "backend": None}
    diagnosis = {
        "backend": None, "backend_attempts": backend_attempts,
        "pages": [], "layouts": {}, "bands": {}, "accounting": None,
        "continuations": [], "plain_mode": False,
    }
    extraction_txt = ""
    if rec is not None:
        extraction_txt = pdflib.dump_extraction(
            rec, os.path.join(args.out, "extraction.txt"))
        built = orderlib.build_blocks(rec)
        doc["blocks"] = built["blocks"]
        doc["order"] = built["order"]
        doc["layouts"] = built["layouts"]
        doc["pages_meta"] = built["pages_meta"]
        doc["backend"] = {"name": rec["name"], "version": rec["version"],
                          "mode": rec["mode"]}
        diagnosis["backend"] = doc["backend"]
        diagnosis["pages"] = [{"page": p["page"], "blocks":
                               len([b for b in built["blocks"]
                                    if b["page"] == p["page"]])}
                              for p in rec["pages"]]
        diagnosis["layouts"] = built["layouts"]
        diagnosis["bands"] = {"headers_repeated": built["headers_repeated"]}
        diagnosis["plain_mode"] = rec["mode"] == "plain"
        structlib.classify(built["blocks"])
        diagnosis["accounting"] = char_accounting(rec, built["blocks"])
        diagnosis["continuations"] = [
            {"from": b["id"], "to": b["continuation_to"]}
            for b in built["blocks"] if b.get("continuation_to")]
    else:
        diagnosis["plain_mode"] = True
        # write an honest empty extraction record
        matlib.write_text(os.path.join(args.out, "extraction.txt"),
                          "=== no backend available ===\n")

    struct_doc = structlib.collect_structures(doc["blocks"]) \
        if doc["blocks"] else {"sections": [], "captions": [],
                               "title": None, "abstract": None,
                               "unresolved_blocks": []}

    buildinfo = {
        "backend": doc["backend"],
        "built_at": built_at,
        "argv": ["run_all.py (paths vary per run; see --input/--work/--out)"],
        "pdf_sha256": matlib.sha256_file(pdf_path),
        "extraction_sha256": (matlib.sha256_file(
            os.path.join(args.out, "extraction.txt"))
            if os.path.isfile(os.path.join(args.out, "extraction.txt")) else None),
        "pages": len(rec["pages"]) if rec else 0,
        "blocks": len(doc["blocks"]),
        "plain_mode": diagnosis["plain_mode"],
    }

    references = []
    for sec in struct_doc["sections"]:
        for r in sec.pop("references", []):
            references.append(r)
    title = struct_doc["title"]
    abstract = struct_doc["abstract"]
    full_text = assemble_full_text(doc) if doc["blocks"] else \
        "unreported: no extraction backend available"
    doc_result = {
        "title": title,
        "abstract": abstract,
        "sections": [{"heading": s["heading"],
                      "heading_block": s["heading_block"],
                      "page": s["page"], "blocks": s["blocks"]}
                     for s in struct_doc["sections"]],
        "captions": struct_doc["captions"],
        "references": references,
        "full_text": full_text,
        "reading_order": doc["order"],
    }
    uncertainty = []
    if rec is None:
        uncertainty.append("no PDF extraction backend was found; no text "
                           "was extracted and all contract fields are "
                           "unreported")
    if diagnosis.get("plain_mode") and rec is not None:
        uncertainty.append("backend mode=%s: no bounding boxes, reading "
                           "order follows draw order and could not be "
                           "verified geometrically" % rec["mode"])
    for p in (rec["pages"] if rec else []):
        if not p["lines"]:
            uncertainty.append("page %d produced no text: likely a scanned "
                               "page without a text layer" % p["page"])
    acc = diagnosis.get("accounting")
    if acc and acc["missing_lines"]:
        uncertainty.append("%d extracted lines were not placed in any block"
                           % acc["missing_lines"])

    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": "pending-audit",
        "backend": doc["backend"],
        "pages": len(rec["pages"]) if rec else 0,
        "output_contract": contract,
        **fill_contract(contract, doc_result),
        "uncertainty": uncertainty,
        "sources": {
            "extraction": "extraction.txt (raw backend dump, per page)",
            "blocks": "blocks.json (evidence: id/page/bbox/band/kind)",
            "diagnosis": "diagnosis.json (layouts/bands/accounting)",
            "task": "task.md" if found["task"] else None,
        },
        "built_at": built_at,
    }
    matlib.write_json(os.path.join(args.out, "blocks.json"),
                      {"backend": doc["backend"], "pages": doc["pages_meta"],
                       "layouts": doc["layouts"],
                       "blocks": doc["blocks"], "order": doc["order"]})
    matlib.write_json(os.path.join(args.out, "buildinfo.json"), buildinfo)
    matlib.write_json(os.path.join(args.out, "diagnosis.json"), diagnosis)
    report = render_report(case, doc_result, result, diagnosis, task_text)
    matlib.write_text(os.path.join(args.out, "report.md"), report)

    qa = pdfaudit.run_audit(
        case=case, result=result, blocks=doc["blocks"], order=doc["order"],
        diagnosis=diagnosis, out_dir=args.out, input_dir=args.input,
        extraction_path=os.path.join(args.out, "extraction.txt"),
        rec_pages=(rec["pages"] if rec else []))
    result["status"] = ("success" if qa["audit_errors"] == 0 and
                        not qa["gaps"] else "partial")
    result["qa"] = {"audit_total": qa["audit_total"],
                    "audit_errors": qa["audit_errors"],
                    "audit_warnings": qa["audit_warnings"]}
    matlib.write_json(os.path.join(args.out, "qa-report.json"), qa)
    matlib.write_json(os.path.join(args.out, "result.json"), result)

    # SHA256SUMS over all outputs except itself
    names = sorted(n for n in os.listdir(args.out)
                   if n != "SHA256SUMS" and
                   os.path.isfile(os.path.join(args.out, n)))
    sums = "\n".join("%s  %s" % (matlib.sha256_file(os.path.join(args.out, n)), n)
                     for n in names) + "\n"
    matlib.write_text(os.path.join(args.out, "SHA256SUMS"), sums)

    print("status=%s backend=%s pages=%d blocks=%d audit %d/%d ok" % (
        result["status"], doc["backend"]["name"] if doc["backend"] else "none",
        buildinfo["pages"], buildinfo["blocks"],
        qa["audit_total"] - qa["audit_errors"], qa["audit_total"]))
    print("wall %.1fs" % (time.time() - t0))
    return 0


def render_report(case, doc_result, result, diagnosis, task_text):
    L = []
    L.append("# PDF 解析报告（pdf-column-doctor）")
    L.append("")
    L.append("case_id: `%s` | status: `%s` | backend: `%s`"
             % (result["case_id"], result["status"],
                result["backend"]["name"] if result["backend"] else "none"))
    if doc_result["title"]:
        L.append("")
        L.append("## 标题（证据 %s）" % doc_result["title"]["block"])
        L.append("")
        L.append("> %s" % doc_result["title"]["text"])
    if doc_result["abstract"]:
        L.append("")
        L.append("## 摘要（证据 %s）" % doc_result["abstract"]["block"])
        L.append("")
        L.append("> %s" % doc_result["abstract"]["text"])
    L.append("")
    L.append("## 正文（按阅读顺序，含跨栏/跨页续接标记）")
    L.append("")
    L.append(doc_result["full_text"])
    if doc_result["captions"]:
        L.append("")
        L.append("## 图表题注")
        L.append("")
        for c in doc_result["captions"]:
            L.append("- %s（%s，p.%d）" % (c["text"], c["block"], c["page"]))
    if doc_result["references"]:
        L.append("")
        L.append("## 参考文献条目")
        L.append("")
        for r in doc_result["references"]:
            L.append("- %s（%s，p.%d）" % (r["text"], r["block"], r["page"]))
    if result["uncertainty"]:
        L.append("")
        L.append("## 不确定与缺口")
        L.append("")
        for u in result["uncertainty"]:
            L.append("- %s" % u)
    acc = diagnosis.get("accounting")
    if acc:
        L.append("")
        L.append("## 覆盖账目")
        L.append("")
        L.append("- 原始提取行 %d，落入块 %d，缺失 %d，多出 %d"
                 % (acc["raw_lines"], acc["block_lines"],
                    acc["missing_lines"], acc["extra_lines"]))
        L.append("- 字符覆盖率 %.1f%%" % acc["chars_accounted_pct"])
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    raise SystemExit(run())
