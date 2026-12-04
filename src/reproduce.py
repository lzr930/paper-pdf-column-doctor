"""Package-level health check for the pdf-column-doctor bundle.

    python src/reproduce.py            # full run (uses a PDF backend if found)
    python src/reproduce.py --quick    # offline rows only

Rows:
  1 budget      - file count / per-file size / total size within limits
  2 syntax      - every .py compiles
  3 utf8        - every bundled file decodes as UTF-8
  4 whitelist   - only platform-allowed extensions
  5 manifest    - arm_manifest.json bundle_files matches disk
  6 example     - committed example audit replays clean (offline)
  7 sha         - committed SHA256SUMS matches the committed files
  8 selfcheck   - 15/15 tamper negatives flip the expected audit check
  9 baseline    - naive extractor fails >= 2 audit checks
 10 rerun       - re-run the pipeline twice, byte-identical outputs
                  (needs a PDF backend; SKIP without one)
 11 no-backend  - --no-backend run is honest: status partial, contract
                  fields unreported, nothing fabricated (no backend needed)
"""

import argparse
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PKG = os.path.dirname(ROOT)  # deliverable dir containing arm-pdfread
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import matlib  # noqa: E402

WHITELIST = (".md", ".json", ".py", ".yaml", ".txt", ".csv")
MAX_FILE = 500 * 1024
MAX_TOTAL = 2 * 1024 * 1024
MAX_FILES = 50
RUNTIME_ONLY_SUFFIXES = (".pdf",)

results = []


def row(name, ok, detail, counted=True):
    results.append({"name": name, "ok": bool(ok), "detail": detail,
                    "counted": counted})
    print("%-4s %-12s %s" % ("PASS" if ok else ("SKIP" if ok is None else "FAIL"),
                             name, detail[:80]))


def bundle_files():
    out = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".t", ".git", "__pycache__",
                                                ".baseline", ".scratch")]
        for name in sorted(names):
            path = os.path.join(base, name)
            out.append(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    return sorted(out)


def check_budget():
    files = bundle_files()
    total = sum(os.path.getsize(os.path.join(ROOT, f)) for f in files)
    big = [f for f in files
           if os.path.getsize(os.path.join(ROOT, f)) > MAX_FILE]
    row("budget", len(files) <= MAX_FILES and total <= MAX_TOTAL and not big,
        "%d files, %d bytes, over-size: %s" % (len(files), total, big[:2]))


def check_syntax():
    bad = []
    for f in bundle_files():
        if f.endswith(".py"):
            try:
                py_compile.compile(os.path.join(ROOT, f), doraise=True)
            except Exception as exc:  # noqa: BLE001
                bad.append("%s: %s" % (f, exc))
    row("syntax", not bad, "%d python files compile%s"
        % (sum(1 for f in bundle_files() if f.endswith(".py")),
           "; bad: %s" % bad[:2] if bad else ""))


def check_utf8():
    bad = []
    for f in bundle_files():
        try:
            with open(os.path.join(ROOT, f), "rb") as h:
                h.read().decode("utf-8")
        except Exception:
            bad.append(f)
    row("utf8", not bad, "%d files decode as UTF-8%s"
        % (len(bundle_files()), "; bad: %s" % bad[:3] if bad else ""))


def check_whitelist():
    bad = [f for f in bundle_files()
           if os.path.splitext(f)[1].lower() not in WHITELIST]
    row("whitelist", not bad, "all files within %s%s"
        % (",".join(WHITELIST), "; bad: %s" % bad[:3] if bad else ""))


def check_manifest():
    path = os.path.join(ROOT, "arm_manifest.json")
    if not os.path.isfile(path):
        row("manifest", False, "arm_manifest.json missing")
        return
    m = json.load(open(path, encoding="utf-8"))
    listed = set(m.get("bundle_files", []))
    disk = set(bundle_files())
    extra = sorted(disk - listed)
    missing = sorted(listed - disk)
    row("manifest", not extra and not missing,
        "manifest==disk (%d files)%s%s"
        % (len(disk), " extra=%s" % extra[:3] if extra else "",
           " missing=%s" % missing[:3] if missing else ""))


def check_example():
    out = os.path.join(ROOT, "examples", "demo-case", "output")
    need = ("result.json", "blocks.json", "extraction.txt",
            "qa-report.json", "diagnosis.json")
    if not all(os.path.isfile(os.path.join(out, n)) for n in need):
        row("example", False, "committed example incomplete")
        return
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import pdfaudit  # noqa: E402
    case = matlib.read_json(os.path.join(ROOT, "examples/demo-case/input/case.json"))
    result = matlib.read_json(os.path.join(out, "result.json"))
    blocks_doc = matlib.read_json(os.path.join(out, "blocks.json"))
    diagnosis = matlib.read_json(os.path.join(out, "diagnosis.json"))
    qa = pdfaudit.run_audit(case=case, result=result,
                            blocks=blocks_doc["blocks"],
                            order=blocks_doc["order"], diagnosis=diagnosis,
                            extraction_path=os.path.join(out, "extraction.txt"))
    row("example", qa["audit_errors"] == 0,
        "audit %d/%d ok on committed example"
        % (qa["audit_total"] - qa["audit_errors"], qa["audit_total"]))


def check_sha():
    out = os.path.join(ROOT, "examples", "demo-case", "output")
    sums = os.path.join(out, "SHA256SUMS.txt")
    if not os.path.isfile(sums):
        row("sha", False, "SHA256SUMS missing")
        return
    bad = []
    for ln in matlib.read_text(sums).splitlines():
        if not ln.strip():
            continue
        digest, name = ln.split("  ", 1)
        path = os.path.join(out, name)
        if not os.path.isfile(path):
            bad.append("%s: missing" % name)
        elif hashlib.sha256(open(path, "rb").read()).hexdigest() != digest:
            bad.append("%s: mismatch" % name)
    row("sha", not bad, "committed SHA256SUMS verified%s"
        % ("; bad: %s" % bad[:3] if bad else ""))


def check_selfcheck():
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "selfcheck.py"),
         "--work", os.path.join(ROOT, ".t", "reproduce-selfcheck")],
        capture_output=True, text=True, timeout=600)
    tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
    row("selfcheck", proc.returncode == 0, tail[0])


def check_baseline():
    work = os.path.join(ROOT, ".t", "reproduce-baseline")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "baseline.py"),
         "--work", os.path.join(work, "work"), "--out", os.path.join(work, "out")],
        capture_output=True, text=True, timeout=600)
    fails = (proc.stdout or "").count("FAIL ")
    row("baseline", proc.returncode == 0 and fails >= 2,
        "naive extractor fails %d audit checks (expected >= 2)" % fails)


def run_pipeline(out_dir, work_dir, built_at):
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "run_all.py"),
         "--input", os.path.join(ROOT, "examples", "demo-case", "input"),
         "--work", work_dir, "--out", out_dir, "--built-at", built_at],
        capture_output=True, text=True, timeout=600,
        env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return proc


def check_rerun():
    try:
        import pdfminer  # noqa: F401
    except Exception:
        row("rerun", None, "no PDF backend available; skipped (honest)")
        return
    work_root = os.path.join(ROOT, ".t", "reproduce-rerun")
    built_at = "2026-12-04T00:00:00Z"
    outs = []
    for tag in ("run-a", "run-b"):
        out_dir = os.path.join(work_root, tag)
        proc = run_pipeline(out_dir, os.path.join(work_root, tag + "-work"),
                            built_at)
        if proc.returncode != 0:
            row("rerun", False, "pipeline failed: %s" % proc.stderr[-150:])
            return
        outs.append(out_dir)
    a, b = outs
    names = sorted(set(os.listdir(a)) | set(os.listdir(b)))
    diffs = []
    for n in names:
        pa, pb = os.path.join(a, n), os.path.join(b, n)
        if not os.path.isfile(pa) or not os.path.isfile(pb):
            diffs.append("%s: presence" % n)
        elif open(pa, "rb").read() != open(pb, "rb").read():
            diffs.append("%s: bytes" % n)
    row("rerun", not diffs, "two runs byte-identical (%d files)%s"
        % (len(names), "; diffs: %s" % diffs[:3] if diffs else ""))


def check_no_backend():
    work_root = os.path.join(ROOT, ".t", "reproduce-noeng")
    out_dir = os.path.join(work_root, "out")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "run_all.py"),
         "--input", os.path.join(ROOT, "examples", "demo-case", "input"),
         "--work", os.path.join(work_root, "work"), "--out", out_dir,
         "--built-at", "2026-12-04T00:00:00Z", "--no-backend"],
        capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        row("no-backend", False, "run failed: %s" % proc.stderr[-150:])
        return
    result = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
    honest = (result["status"] == "partial"
              and result.get("uncertainty")
              and all("unreported" in str(v) or v is None
                      for k, v in result.items()
                      if k in ("title", "abstract"))
              and not result.get("sections"))
    row("no-backend", bool(honest),
        "status=%s, uncertainty=%d, no invented data"
        % (result["status"], len(result.get("uncertainty", []))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    check_budget()
    check_syntax()
    check_utf8()
    check_whitelist()
    check_manifest()
    check_example()
    check_sha()
    check_selfcheck()
    check_baseline()
    if not args.quick:
        check_rerun()
    check_no_backend()
    counted = [r for r in results if r["counted"]]
    passed = sum(1 for r in counted if r["ok"])
    print("reproduce %d/%d rows passed" % (passed, len(counted)))
    matlib.write_json(os.path.join(ROOT, ".t", "reproduce-report.json"),
                      {"rows": results, "passed": passed,
                       "total": len(counted)})
    return 0 if passed == len(counted) else 1


if __name__ == "__main__":
    raise SystemExit(main())
