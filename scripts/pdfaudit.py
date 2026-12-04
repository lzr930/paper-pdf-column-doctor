"""Audit: 12 offline checks replaying every claim against real artefacts.

The audit never needs a PDF backend: it reads extraction.txt (raw backend
dump), blocks.json evidence and result.json, and verifies consistency
between them. A tampered artefact fails loudly.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import matlib  # noqa: E402
import orderlib  # noqa: E402

TERMINAL = orderlib.TERMINAL
HEADING_NUM = re.compile(r"^\d+(\.\d+)*\s+\S")


def _audit_row(rows, name, ok, detail=""):
    rows.append({"name": name, "ok": bool(ok), "detail": detail})


def parse_extraction(path):
    """extraction.txt -> {page: [normalised lines]}."""
    pages = {}
    cur = None
    if not os.path.isfile(path):
        return pages
    for ln in matlib.read_text(path).splitlines():
        m = re.match(r"^=== page (\d+) ===$", ln)
        if m:
            cur = int(m.group(1))
            pages[cur] = []
        elif cur is not None and ln.strip():
            pages[cur].append(orderlib.norm(ln))
    return pages


def check_schema(case, result, rows):
    missing = []
    if result.get("case_id") in (None, "", "unknown"):
        missing.append("case_id")
    for field in (result.get("output_contract") or {}):
        if field not in result:
            missing.append("contract:%s" % field)
    for req in ("status", "uncertainty", "sources"):
        if req not in result:
            missing.append(req)
    _audit_row(rows, "SCHEMA_FIELDS", not missing,
               "missing: %s" % missing if missing else
               "case_id + %d contract fields + status/uncertainty/sources"
               % len(result.get("output_contract") or {}))


def check_no_fabricated(blocks, extraction, rows):
    """Every block line must exist in the raw extraction (normalised)."""
    raw = set()
    for page_lines in extraction.values():
        raw.update(page_lines)
    bad = []
    for b in blocks:
        for ln in b["raw_lines"]:
            n = orderlib.norm(ln)
            if n and n not in raw:
                bad.append("%s: %s" % (b["id"], n[:40]))
    _audit_row(rows, "NO_FABRICATED", not bad,
               "%d lines replayed; offenders: %s" % (
                   sum(len(b["raw_lines"]) for b in blocks),
                   bad[:3] if bad else "none"))


def check_coverage(blocks, extraction, rows):
    """Every extracted line must be placed in some block (or accounted)."""
    placed = set()
    for b in blocks:
        for ln in b["raw_lines"]:
            placed.add(orderlib.norm(ln))
    missing = []
    total = 0
    for page in sorted(extraction):
        for ln in extraction[page]:
            total += 1
            if ln not in placed:
                missing.append("p%d: %s" % (page, ln[:40]))
    _audit_row(rows, "COVERAGE", not missing,
               "%d/%d raw lines placed; missing: %s" % (
                   total - len(missing), total,
                   missing[:3] if missing else "none"))


def check_order_invariant(blocks, order, rows):
    """Every block exactly once; per page column zones never interleave."""
    seen = []
    for page, ids in sorted(order.items()):
        seen.extend(ids)
    all_ids = {b["id"] for b in blocks}
    dupes = [i for i in set(seen) if seen.count(i) > 1]
    absent = sorted(all_ids - set(seen))
    fake = sorted(set(seen) - all_ids)
    ok = not dupes and not absent and not fake
    _audit_row(rows, "ORDER_COMPLETE", ok,
               "dupes=%s absent=%s fake=%s" % (dupes[:3], absent[:3], fake[:3]))
    # within one page: left-column blocks must not be interleaved with right
    bad = []
    by_id = {b["id"]: b for b in blocks}
    for page, ids in sorted(order.items()):
        seq = [by_id[i] for i in ids if i in by_id]
        cols = [b.get("col") for b in seq if b["band"] == "body"]
        # once we are in right column, no more left-column body blocks
        seen_right = False
        for b, c in zip([b for b in seq if b["band"] == "body"], cols):
            if c == "right":
                seen_right = True
            elif c == "left" and seen_right:
                bad.append(b["id"])
    _audit_row(rows, "ORDER_COLUMNS", not bad,
               "left-after-right violations: %s" % (bad[:3] if bad else "none"))


def check_band_separation(blocks, rows):
    """Header/footer lines must not appear inside body blocks (line-level)."""
    band_lines = set()
    for b in blocks:
        if b["band"] != "body":
            band_lines.update(orderlib.norm(ln) for ln in b["raw_lines"]
                              if ln.strip())
    leaks = []
    for b in blocks:
        if b["band"] == "body":
            for ln in b["raw_lines"]:
                n = orderlib.norm(ln)
                if n and n in band_lines:
                    leaks.append("%s <= %s" % (b["id"], n[:30]))
    _audit_row(rows, "BAND_SEPARATION", not leaks,
               "leaks: %s" % (leaks[:3] if leaks else "none"))


def check_evidence_bind(result, blocks, rows):
    """Every evidence id exists; every bbox inside the page bounds."""
    by_id = {b["id"]: b for b in blocks}
    missing = []
    for key in ("title", "abstract"):
        ev = result.get(key)
        if ev and ev.get("block") not in by_id:
            missing.append("%s: %s" % (key, ev.get("block")))
    for sec in result.get("sections", []):
        if sec.get("heading_block") not in by_id:
            missing.append("section: %s" % sec.get("heading_block"))
        for bid in sec.get("blocks", []):
            if bid not in by_id:
                missing.append("secblock: %s" % bid)
    for c in result.get("captions", []):
        if c.get("block") not in by_id:
            missing.append("caption: %s" % c.get("block"))
    for r in result.get("references", []):
        if r.get("block") not in by_id:
            missing.append("ref: %s" % r.get("block"))
    out_of_bounds = []
    for b in blocks:
        bb = b.get("bbox")
        if bb is None:
            continue
        if bb[0] < 0 or bb[1] < 0 or bb[2] > 1000 or bb[3] > 1000 or bb[2] < bb[0] or bb[3] < bb[1]:
            out_of_bounds.append(b["id"])
    _audit_row(rows, "EVIDENCE_BIND", not missing and not out_of_bounds,
               "missing=%s bbox_bad=%s" % (missing[:3], out_of_bounds[:3]))


def check_quotes_verbatim(result, blocks, rows):
    """Title/abstract/captions/references quotes must replay from blocks."""
    by_id = {b["id"]: b for b in blocks}
    bad = []
    for key in ("title", "abstract"):
        ev = result.get(key)
        if ev:
            src = by_id.get(ev.get("block"), {}).get("text", "")
            if orderlib.norm(ev.get("text", "")) != orderlib.norm(src):
                bad.append(key)
    for c in result.get("captions", []):
        src = by_id.get(c.get("block"), {}).get("text", "")
        if orderlib.norm(c.get("text", "")) != orderlib.norm(src):
            bad.append("caption:%s" % c.get("block"))
    for r in result.get("references", []):
        src = by_id.get(r.get("block"), {}).get("text", "")
        if orderlib.norm(r.get("text", "")) != orderlib.norm(src):
            bad.append("ref:%s" % r.get("block"))
    _audit_row(rows, "QUOTE_VERBATIM", not bad,
               "mutated: %s" % (bad[:3] if bad else "none"))


def check_captions_kept(result, blocks, rows):
    """Every caption-shaped block must appear in result.captions."""
    listed = {c.get("block") for c in result.get("captions", [])}
    missing = [b["id"] for b in blocks if b.get("kind") == "caption"
               and b["id"] not in listed]
    _audit_row(rows, "CAPTIONS_KEPT", not missing,
               "missing: %s" % (missing[:3] if missing else "none"))


def check_refs_located(result, blocks, rows):
    """Reference items collected with evidence, or explicitly absent."""
    ref_blocks = [b for b in blocks if b.get("kind") == "reference"]
    listed = {r.get("block") for r in result.get("references", [])}
    missing = [b["id"] for b in ref_blocks if b["id"] not in listed]
    # honest absence: no ref blocks and no refs listed is fine (recorded)
    ok = not missing
    _audit_row(rows, "REFS_LOCATED", ok,
               "%d ref blocks, %d listed, missing=%s" % (
                   len(ref_blocks), len(listed),
                   missing[:3] if missing else "none"))


def check_no_text_layer(diagnosis, result, rows):
    """Pages with no text must be flagged, never guessed."""
    pages_meta = diagnosis.get("pages", [])
    empty = [p["page"] for p in pages_meta if p.get("blocks", 0) == 0]
    flag = []
    for u in result.get("uncertainty", []):
        m = re.search(r"page (\d+) produced no text", u)
        if m:
            flag.append(int(m.group(1)))
    ok = set(empty) == set(flag)
    _audit_row(rows, "NO_TEXT_LAYER_MARKED", ok,
               "empty=%s flagged=%s" % (empty, flag))


def check_continuations(blocks, rows):
    """Continuation links: ids valid, punctuation conditions hold."""
    by_id = {b["id"]: b for b in blocks}
    bad = []
    count = 0
    for b in blocks:
        nxt_id = b.get("continuation_to")
        if not nxt_id:
            continue
        count += 1
        nxt = by_id.get(nxt_id)
        if nxt is None:
            bad.append("%s: target missing" % b["id"])
            continue
        if TERMINAL.search(b["text"]):
            bad.append("%s: already terminal" % b["id"])
        if not nxt["text"][:1].islower():
            bad.append("%s: target starts uppercase" % b["id"])
    _audit_row(rows, "CONTINUATION_LINKS", not bad,
               "%d links checked; bad: %s" % (count, bad[:3] if bad else "none"))


def check_block_evidence(result, blocks, rows):
    """In layout mode every body block must carry bbox + column evidence."""
    mode = (result.get("backend") or {}).get("mode")
    if mode != "layout":
        _audit_row(rows, "BLOCK_EVIDENCE", True,
                   "mode=%s: geometry evidence not required" % mode)
        return
    missing = [b["id"] for b in blocks
               if b["band"] == "body" and
               (b.get("bbox") is None or b.get("col") is None)]
    _audit_row(rows, "BLOCK_EVIDENCE", not missing,
               "%d/%d body blocks with geometry evidence%s" % (
                   len(blocks) - len(missing), len(blocks),
                   "; missing: %s" % missing[:3] if missing else ""))


def check_structure_report(result, rows):
    """Each structural element is either reported with evidence or its
    absence is declared in uncertainty — never silently dropped."""
    unc = " ".join(result.get("uncertainty", []))
    missing = []
    for key in ("title", "abstract", "sections", "captions", "references"):
        v = result.get(key)
        empty = not v
        if empty and key not in unc:
            missing.append(key)
    _audit_row(rows, "STRUCTURE_REPORT", not missing,
               "silent omissions: %s" % (missing if missing else "none"))


def check_text_evidence(result, blocks, rows):
    """full_text must tag every body block with its evidence id."""
    ft = result.get("full_text") or ""
    missing = [b["id"] for b in blocks if b["band"] == "body"
               and "[%s]" % b["id"] not in ft]
    _audit_row(rows, "FULL_TEXT_EVIDENCE", not missing,
               "%d/%d body blocks tagged%s" % (
                   len(blocks) - len(missing), len(blocks),
                   "; missing: %s" % missing[:3] if missing else ""))


def check_status_honest(result, rows):
    """status must follow from audit outcome + recorded gaps."""
    gaps = bool(result.get("uncertainty"))
    expected = "partial" if gaps else "success"
    ok = result.get("status") in (expected, "pending-audit")
    _audit_row(rows, "STATUS_HONEST", ok,
               "status=%s (uncertainty=%d fields -> expect %s)"
               % (result.get("status"), len(result.get("uncertainty", [])),
                  expected))


def run_audit(case=None, result=None, blocks=None, order=None, diagnosis=None,
              out_dir=None, input_dir=None, extraction_path=None,
              rec_pages=None):
    rows = []
    extraction = parse_extraction(extraction_path) if extraction_path else {}
    check_schema(case or {}, result or {}, rows)
    check_no_fabricated(blocks or [], extraction, rows)
    check_coverage(blocks or [], extraction, rows)
    check_order_invariant(blocks or [], order or {}, rows)
    check_band_separation(blocks or [], rows)
    check_evidence_bind(result or {}, blocks or [], rows)
    check_quotes_verbatim(result or {}, blocks or [], rows)
    check_captions_kept(result or {}, blocks or [], rows)
    check_refs_located(result or {}, blocks or [], rows)
    check_no_text_layer(diagnosis or {}, result or {}, rows)
    check_continuations(blocks or [], rows)
    check_block_evidence(result or {}, blocks or [], rows)
    check_structure_report(result or {}, rows)
    check_text_evidence(result or {}, blocks or [], rows)
    check_status_honest(result or {}, rows)
    errors = sum(1 for r in rows if not r["ok"])
    warnings = 0
    gaps = bool(result.get("uncertainty")) if result else False
    return {"audit_total": len(rows), "audit_errors": errors,
            "audit_warnings": warnings, "audit_rows": rows,
            "gaps": gaps}


def main():
    ap = __import__("argparse").ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    case = matlib.read_json(os.path.join(args.input, "case.json"))
    result = matlib.read_json(os.path.join(args.out, "result.json"))
    blocks_doc = matlib.read_json(os.path.join(args.out, "blocks.json"))
    diagnosis = matlib.read_json(os.path.join(args.out, "diagnosis.json"))
    qa = run_audit(case=case, result=result, blocks=blocks_doc["blocks"],
                   order=blocks_doc["order"], diagnosis=diagnosis,
                   out_dir=args.out, input_dir=args.input,
                   extraction_path=os.path.join(args.out, "extraction.txt"))
    for r in qa["audit_rows"]:
        print("%-4s %-22s %s" % ("PASS" if r["ok"] else "FAIL",
                                 r["name"], r["detail"][:70]))
    print("audit %d/%d ok" % (qa["audit_total"] - qa["audit_errors"],
                              qa["audit_total"]))
    return 0 if qa["audit_errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
