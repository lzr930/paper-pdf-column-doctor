"""Self-check: audit replay on the committed example + tamper negatives.

Everything is offline (no PDF backend needed): the audit replays
extraction.txt / blocks.json / result.json against each other, and each
tamper case mutates one artefact in a fresh copy and expects a specific
check to flip to FAIL.

    python scripts/selfcheck.py --input examples/demo-case/input \
        --work <scratch-dir> [--out examples/demo-case/output]
"""

import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import matlib  # noqa: E402
import pdfaudit  # noqa: E402


def load_case(out_dir):
    case = matlib.read_json(os.path.join(ROOT, "examples/demo-case/input/case.json"))
    result = matlib.read_json(os.path.join(out_dir, "result.json"))
    blocks_doc = matlib.read_json(os.path.join(out_dir, "blocks.json"))
    diagnosis = matlib.read_json(os.path.join(out_dir, "diagnosis.json"))
    return case, result, blocks_doc, diagnosis


def audit_dir(case, result, blocks_doc, diagnosis, extraction_path):
    return pdfaudit.run_audit(
        case=case, result=result, blocks=blocks_doc["blocks"],
        order=blocks_doc["order"], diagnosis=diagnosis,
        out_dir=None, input_dir=None, extraction_path=extraction_path)


def failed_checks(qa):
    return {r["name"] for r in qa["audit_rows"] if not r["ok"]}


def edit_json(path, mutator):
    doc = matlib.read_json(path)
    mutator(doc)
    matlib.write_json(path, doc)


def edit_text(path, mutator):
    s = matlib.read_text(path)
    matlib.write_text(path, mutator(s))


def prepare_work(work, out_dir):
    """One fresh copy of the committed output per tamper case."""
    matlib.ensure_dir(work)
    cases = []
    for no in range(1, TAMPER_CASES + 1):
        target = os.path.join(work, "case-%02d" % no)
        shutil.copytree(out_dir, target, dirs_exist_ok=True)
        cases.append(target)
    return cases


TAMPER_CASES = 14


def run_tampers(cases):
    """Returns list of (case_no, expected_check, ok, detail)."""
    out = []
    c = cases

    # 01: fabricate a body line inside blocks.json
    def m01(doc):
        doc["blocks"][2]["raw_lines"].append("This sentence was never in the PDF.")
        doc["blocks"][2]["text"] += " This sentence was never in the PDF."
    edit_json(os.path.join(c[0], "blocks.json"), m01)
    out.append((1, "NO_FABRICATED", c[0]))

    # 02: drop a raw line from a block (coverage gap)
    def m02(doc):
        doc["blocks"][3]["raw_lines"].pop()
    edit_json(os.path.join(c[1], "blocks.json"), m02)
    out.append((2, "COVERAGE", c[1]))

    # 03: duplicate a block id in the reading order
    def m03(doc):
        page = sorted(doc["order"])[0]
        doc["order"][page].append(doc["order"][page][0])
    edit_json(os.path.join(c[2], "blocks.json"), m03)
    out.append((3, "ORDER_COMPLETE", c[2]))

    # 04: interleave columns (a right-column block before a left one)
    def m04(doc):
        page = sorted(doc["order"])[0]
        ids = doc["order"][page]
        blocks = doc["blocks"]
        by_id = {b["id"]: b for b in blocks}
        lefts = [i for i in ids if by_id[i].get("col") == "left"]
        rights = [i for i in ids if by_id[i].get("col") == "right"]
        if lefts and rights:
            ids.remove(rights[0])
            ids.insert(ids.index(lefts[0]), rights[0])
    edit_json(os.path.join(c[3], "blocks.json"), m04)
    out.append((4, "ORDER_COLUMNS", c[3]))

    # 05: leak a header line into a body block
    def m05(doc):
        hdr = next(b for b in doc["blocks"] if b["band"] == "header")
        body = next(b for b in doc["blocks"] if b["band"] == "body")
        body["raw_lines"].append(hdr["raw_lines"][0])
    edit_json(os.path.join(c[4], "blocks.json"), m05)
    out.append((5, "BAND_SEPARATION", c[4]))

    # 06: point an evidence id at a nonexistent block
    def m06(doc):
        doc["blocks"][1]["id"] = "p99-b99"
    edit_json(os.path.join(c[5], "blocks.json"), m06)
    out.append((6, "ORDER_COMPLETE", c[5]))

    # 07: mutate the title quote in result.json
    def m07(doc):
        if doc.get("title"):
            doc["title"]["text"] = doc["title"]["text"] + " (allegedly)"
    edit_json(os.path.join(c[6], "result.json"), m07)
    out.append((7, "QUOTE_VERBATIM", c[6]))

    # 08: drop a caption from result.json
    def m08(doc):
        if doc.get("captions"):
            doc["captions"].pop()
    edit_json(os.path.join(c[7], "result.json"), m08)
    out.append((8, "CAPTIONS_KEPT", c[7]))

    # 09: drop a reference entry
    def m09(doc):
        if doc.get("references"):
            doc["references"].pop()
    edit_json(os.path.join(c[8], "result.json"), m09)
    out.append((9, "REFS_LOCATED", c[8]))

    # 10: inject a fake gap while still claiming success
    def m10(doc):
        doc["uncertainty"] = ["injected: page 9 produced no text"]
    edit_json(os.path.join(c[9], "result.json"), m10)
    out.append((10, "STATUS_HONEST", c[9]))

    # 11: break a continuation link target
    def m11(doc):
        for b in doc["blocks"]:
            if b.get("continuation_to"):
                b["continuation_to"] = "p99-b99"
                break
    edit_json(os.path.join(c[10], "blocks.json"), m11)
    out.append((11, "CONTINUATION_LINKS", c[10]))

    # 12: claim success while pages are missing from the order map
    def m12(doc):
        doc["order"].pop(sorted(doc["order"])[-1], None)
    edit_json(os.path.join(c[11], "blocks.json"), m12)
    out.append((12, "ORDER_COMPLETE", c[11]))

    # 13: corrupt extraction.txt (remove a line that occurs exactly once,
    # so the block text no longer replays from the raw dump)
    def m13(s):
        lines = s.splitlines()
        from collections import Counter
        cnt = Counter(ln.strip() for ln in lines
                      if ln.strip() and not ln.startswith("==="))
        idx = next(i for i, ln in enumerate(lines)
                   if ln.strip() and not ln.startswith("===")
                   and cnt[ln.strip()] == 1)
        return "\n".join(lines[:idx] + lines[idx + 1:]) + "\n"
    edit_text(os.path.join(c[12], "extraction.txt"), m13)
    out.append((13, "NO_FABRICATED", c[12]))

    # 14: remove case_id from result.json
    def m14(doc):
        doc.pop("case_id", None)
    edit_json(os.path.join(c[13], "result.json"), m14)
    out.append((14, "SCHEMA_FIELDS", c[13]))

    results = []
    for no, expected, path in out:
        case, result, blocks_doc, diagnosis = load_case(path)
        qa = audit_dir(case, result, blocks_doc, diagnosis,
                       os.path.join(path, "extraction.txt"))
        got = failed_checks(qa)
        ok = expected in got
        results.append((no, expected, ok, sorted(got)))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.path.join(ROOT, "examples/demo-case/input"))
    ap.add_argument("--out", default=os.path.join(ROOT, "examples/demo-case/output"))
    ap.add_argument("--work", default=os.path.join(ROOT, ".t", "selfcheck"))
    args = ap.parse_args()

    passed = 0
    total = 0

    # 1) replay the audit on the committed example: must be clean
    total += 1
    case, result, blocks_doc, diagnosis = load_case(args.out)
    qa = audit_dir(case, result, blocks_doc, diagnosis,
                   os.path.join(args.out, "extraction.txt"))
    clean = qa["audit_errors"] == 0
    print("%-4s replay audit %d/%d on committed example"
          % ("PASS" if clean else "FAIL", qa["audit_total"] - qa["audit_errors"],
             qa["audit_total"]))
    passed += clean

    # 2) tamper negatives
    cases = prepare_work(args.work, args.out)
    for no, expected, ok, got in run_tampers(cases):
        total += 1
        passed += ok
        print("%-4s tamper %02d -> %s (saw %s)"
              % ("PASS" if ok else "FAIL", no, expected, ",".join(got) or "none"))

    print("selfcheck %d/%d checks passed" % (passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
