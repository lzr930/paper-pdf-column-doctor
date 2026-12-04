"""Generate the demo two-column PDF (pure ASCII, hand-crafted, correct xref).

The bundle whitelist only accepts UTF-8 text files, so the demo PDF must be
pure ASCII (which is valid UTF-8). Standard 14 fonts + ASCII Tj text only —
no binary streams, no compression. It ships as project/paper.pdf.txt and is
restored to paper.pdf by discover at runtime.

    python tools/make_demo_pdf.py   (from the package root)
"""

import os

PAGE_W, PAGE_H = 612, 792
L_X, R_X, COL_W = 57, 307, 235
FULL_X, FULL_W = 57, 485
TOP_Y, BOT_Y = 740, 60
LEAD = 10.5

F_REG = "F1"   # Times-Roman
F_BOLD = "F2"  # Times-Bold
F_ITAL = "F3"  # Times-Italic

HEADER = "Proc. Workshop on Scientific Document Parsing -- 2026"


def esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def line(x, y, font, size, text):
    return "BT /%s %g Tf %.1f %.1f Td (%s) Tj ET" % (font, size, x, y, esc(text))


def wrap(text, width_chars):
    words, lines, cur = text.split(), [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) > width_chars and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def para(x, y_start, text, width_chars, font=F_REG, size=8):
    """Draw a wrapped paragraph; returns (ops, y_after_last_line)."""
    ops, y = [], y_start
    for ln in wrap(text, width_chars):
        ops.append(line(x, y, font, size, ln))
        y -= LEAD
    return ops, y + LEAD


# ---------------------------------------------------------------- content ----

TITLE = "Reading Order Recovery for Two-Column Scientific PDFs"
AUTHORS = "A. Curator, B. Verifier and C. Auditor"
ABSTRACT = ("We present a layout-aware extraction pipeline that recovers the " \
    "reading order of two-column scientific PDFs. " \
    "Blocks are grouped into full-width bands and columns; repeated header " \
    "and footer bands are separated from the body; every retained block " \
    "keeps a page number and a bounding box so each statement can be traced " \
    "back to its origin. On a two-page mixed-layout article the pipeline " \
    "accounts for 100 percent of extracted characters and never interleaves " \
    "columns. Missing pieces, such as pages without a text layer, are " \
    "reported as uncertainty instead of being guessed.")

INTRO_1 = ("1  Introduction", F_BOLD)  # heading marker
INTRO_BODY = ("Scientific papers are usually typeset in two columns. A naive "
              "extractor concatenates text in draw order or visual order and "
              "produces sentences that splice the two columns together. "
              "Downstream tasks such as translation, question answering and "
              "knowledge extraction then read broken sentences. The first "
              "step of reliable parsing is therefore a correct reading order.")
INTRO_2 = ("We keep three invariants. First, no character is dropped "
           "silently: everything the backend extracts is either placed in "
           "the body, kept as a header or footer band, or reported as "
           "unresolved. Second, columns never interleave inside one band. "
           "Third, every block carries a page and a bounding box.")

METHODS_1 = "2  Methods"
METHODS_BODY = ("The pipeline works in five steps. Discover reads the case "
                "metadata and locates the PDF. Probe selects an extraction "
                "backend and records its name and version. Extract turns the "
                "page into text lines with boxes. Order detects the column "
                "layout, separates repeated bands and sorts blocks. Audit "
                "replays every claim against the raw extraction before the "
                "result is assembled, so a broken run fails loudly rather "
                "than shipping a smooth-looking guess.")
METHODS_HYPH = ("Cross-page continuation is recorded, not merged: when a "
                "column ends mid-sentence we link the two blocks and let the "
                "reader join them with one click. Line-end hyphenation is "
                "repaired inside a block and the repair")

RESULTS_H = "3  Results"
RESULTS_BODY = ("Table 1 lists the coverage of the demo run. The whole "
                "article is recovered with no interleaving.")
FIG_CAPTION = "Figure 1: Reading order recovery on the two-column demo article."
CONCL_H = "4  Conclusion"
CONCL_BODY = ("Order first, then structure, then claims: with page-level "
              "evidence attached to every block, downstream agents can quote "
              "the source instead of trusting a fluent forgery. The demo "
              "run leaves nothing unresolved, which the audit verifies "
              "explicitly.")
REFS_H = "References"
REFS = [
    "[1] R. Smith. An overview of the PDF file format. 1995.",
    "[2] pdfminer.six: PDF parsing with layout analysis. 2026.",
    "[3] T. Reader. Column detection heuristics for academic layout. 2024.",
]

COVER_ROWS = [
    ("source", "chars", "placed"),
    ("body", "3180", "3180"),
    ("header/footer", "116", "116"),
    ("captions", "67", "67"),
]


def table_ops(x, y):
    ops = [line(x, y, F_BOLD, 7, "Table 1: Coverage of the demo run.")]
    y -= LEAD
    for label, a, b in COVER_ROWS:
        ops.append(line(x, y, F_REG, 7, "%-16s %8s %8s" % (label, a, b)))
        y -= LEAD
    return ops, y


def page_ops(no, body_kind):
    """body_kind: 'p1' or 'p2'."""
    ops = []
    # repeated header band (top, full width) + footer band (page number)
    ops.append(line(FULL_X, 764, F_ITAL, 7, HEADER))
    ops.append(line(300, 40, F_REG, 7, str(no)))

    if body_kind == "p1":
        # full-width band: title / authors / abstract
        y = TOP_Y - 2
        ops.append(line(FULL_X, y, F_BOLD, 14, TITLE))
        y -= 22
        ops.append(line(FULL_X, y, F_REG, 9, AUTHORS))
        y -= 20
        ops.append(line(FULL_X, y, F_BOLD, 9, "Abstract"))
        y -= 14
        abs_ops, y = para(FULL_X, y, ABSTRACT, 105)
        ops.extend(abs_ops)

        # two-column zone below the abstract band
        col_top = 520
        ops.append(line(L_X, col_top, INTRO_1[1], 10, INTRO_1[0]))
        p_ops, yL = para(L_X, col_top - 16, INTRO_BODY, 62)
        ops.extend(p_ops)
        p_ops, yL = para(L_X, yL - 6, INTRO_2, 62)      # ends mid-sentence
        ops.extend(p_ops)
        ops.append(line(R_X, col_top, F_BOLD, 10, METHODS_1))
        p_ops, yR = para(R_X, col_top - 16, METHODS_BODY, 62)
        ops.extend(p_ops)
        yR -= 6
        # explicit hyphenation across a line end ("theo-" / "retical")
        hyph_lines = [
            "Cross-page continuation is recorded, not merged: when a",
            "column ends mid-sentence we link the two blocks and let the",
            "reader join them with one click; hyphenation like theo-",
            "retical models is re-joined inside a block and counted.",
        ]
        for hl in hyph_lines:
            ops.append(line(R_X, yR, F_REG, 8, hl))
            yR -= LEAD
        yR -= 4
        # page ends mid-sentence on purpose: page 2 continues with "counts"
        ops.append(line(R_X, yR, F_REG, 8, "Every backend reports the repair"))
        yR -= LEAD
    else:
        col_top = TOP_Y
        # cross-page continuation of the page-1 right column (starts lowercase)
        p_ops, yL = para(L_X, col_top, "counts are reported to the run log "
                                     "for every backend and every round.", 62)
        ops.extend(p_ops)
        yL -= 8
        ops.append(line(L_X, yL, F_BOLD, 10, RESULTS_H))
        yL -= 16
        p_ops, yL = para(L_X, yL, RESULTS_BODY, 62)
        ops.extend(p_ops)
        t_ops, yL = table_ops(L_X, yL - 12)
        ops.extend(t_ops)
        # left column continues with the figure caption
        yL -= 12
        cap = wrap(FIG_CAPTION, 62)
        for ln in cap:
            ops.append(line(L_X, yL, F_ITAL, 7, ln))
            yL -= LEAD
        # right column: conclusion + references
        ops.append(line(R_X, col_top, F_BOLD, 10, CONCL_H))
        p_ops, yR = para(R_X, col_top - 16, CONCL_BODY, 62)
        ops.extend(p_ops)
        yR -= 14
        ops.append(line(R_X, yR, F_BOLD, 10, REFS_H))
        yR -= 20
        for r in REFS:
            p_ops, yR = para(R_X, yR, r, 62)
            ops.extend(p_ops)
            yR -= 4
    return ops


def build_page(idx, body_kind):
    ops = page_ops(idx, body_kind)
    stream = "\n".join(ops).encode("ascii")
    return stream


def assemble():
    pages = [build_page(1, "p1"), build_page(2, "p2")]
    objs = {}
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"
    objs[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> "
               b"/Contents 8 0 R >>")
    objs[4] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> "
               b"/Contents 9 0 R >>")
    objs[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>"
    objs[6] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold >>"
    objs[7] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic >>"
    objs[8] = (b"<< /Length %d >>\nstream\n" % len(pages[0])) + pages[0] + b"\nendstream"
    objs[9] = (b"<< /Length %d >>\nstream\n" % len(pages[1])) + pages[1] + b"\nendstream"
    objs[10] = (b"<< /Type /Info /Title (Reading Order Recovery for Two-Column "
                b"Scientific PDFs) /Author (A. Curator) /Producer (demo-gen) >>")

    out = bytearray(b"%PDF-1.4\n% ascii-only demo pdf, generated by make_demo_pdf.py\n")
    offsets = {}
    for no in sorted(objs):
        offsets[no] = len(out)
        out += b"%d 0 obj\n" % no + objs[no] + b"\nendobj\n"
    xref_at = len(out)
    n = max(objs) + 1
    out += b"xref\n0 %d\n" % n
    out += b"0000000000 65535 f \n"
    for no in range(1, n):
        out += b"%010d 00000 n \n" % offsets[no]
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Info 10 0 R >>\n"
            b"startxref\n%d\n%%%%EOF\n" % (n, xref_at))
    return bytes(out)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    target = os.path.join(here, "..", "examples", "demo-case", "input",
                          "project", "paper.pdf.txt")
    data = assemble()
    with open(target, "wb") as h:
        h.write(data)
    # sanity: pure ASCII and parses with pdfminer
    assert all(b < 128 for b in data), "non-ascii byte found"
    from pdfminer.high_level import extract_text
    txt = extract_text(target)
    print("wrote %s (%d bytes, ascii-only, extracted %d chars)"
          % (os.path.abspath(target), len(data), len(txt)))
    return 0


if __name__ == "__main__":
    sys_exit = main()
    raise SystemExit(sys_exit)
