"""Band separation, column detection and reading-order recovery.

Works on the line records from pdflib. For "layout"/"bbox" modes every
line carries a bbox, so ordering is geometric and verifiable; for "plain"
mode ordering degrades to draw order and the caller must record that the
order could not be verified (we never pretend otherwise).

Outputs a block list. Blocks keep every source line verbatim; nothing is
rewritten except the two documented repairs:
  - line-end hyphenation re-join inside a block (counted per block)
  - line join with a single space (whitespace normalisation)
"""

import re
import unicodedata

BAND_TOP_FRAC = 0.92      # y > 92% of page height => header candidate
BAND_BOT_ABS = 60.0       # y1 < 60pt => footer candidate
COL_EPS = 6.0             # tolerance when testing full-column containment
FULL_W_FRAC = 0.60        # width > 60% of usable width => full-width block
MIN_BLOCKS_2COL = 2       # need >=2 blocks per side to call two columns
TERMINAL = re.compile(r"[.!?:;\"'\u201d\u2019)\]]\s*$")


def norm(text):
    """Whitespace-normalise for comparisons (never alters characters)."""
    return " ".join(text.split())


def nfc(text):
    return unicodedata.normalize("NFC", text)


def classify_bands(page, repeated_top_texts, _prev_tops=None):
    """Split a page's lines into header / footer / body lines.

    header: in the top band AND its text repeats on >= 2 pages (a lone
    top-band line such as a page-1 title stays in the body).
    footer: in the bottom band. Returned per page as (headers, footers, body).
    """
    mb = page.get("mediabox") or [0, 0, 612, 792]
    height = mb[3] - mb[1]
    headers, footers, body = [], [], []
    for ln in page["lines"]:
        bb = ln.get("bbox")
        if bb and bb[1] > BAND_TOP_FRAC * height:
            if orderlib_norm(ln["text"]) in repeated_top_texts:
                headers.append(ln)
            else:
                body.append(ln)
        elif bb and bb[3] < BAND_BOT_ABS:
            footers.append(ln)
        else:
            body.append(ln)
    return headers, footers, body


def orderlib_norm(text):
    return " ".join(text.split())


def _line_sort_key(ln):
    bb = ln.get("bbox")
    if not bb:
        return (0.0, 0.0)
    return (-bb[3], bb[0])


def group_lines_to_blocks(lines):
    """Group lines into blocks by vertical gap and horizontal overlap.

    bbox mode: consecutive lines belong to the same block when the gap
    between baselines is small (< 2.2 x leading) and they overlap
    horizontally or sit in the same column half. Line dicts are kept whole
    so font-size evidence survives grouping.
    plain mode: blank-line free runs become blocks (draw order).
    """
    blocks = []
    cur = None
    prev_bb = None  # gap is measured against the previous LINE, not the
    for ln in lines:  # union bbox (which would drift upward while merging)
        bb = ln.get("bbox")
        if bb is None:
            if cur is not None:
                blocks.append(cur)
                cur = None
            blocks.append({"bbox": None, "lines": [ln]})
            continue
        merged = False
        if cur is not None and cur.get("bbox") and prev_bb is not None:
            # baseline-to-baseline distance via line mid-y: robust to
            # differing font sizes (bbox-gap welds a small heading onto the
            # paragraph above it)
            dist = (prev_bb[1] + prev_bb[3]) / 2.0 - (bb[1] + bb[3]) / 2.0
            overlap = min(prev_bb[2], bb[2]) - max(prev_bb[0], bb[0])
            thresh = 1.45 * max(9.0, prev_bb[3] - prev_bb[1],
                                bb[3] - bb[1])
            if 0 < dist < thresh and overlap > -COL_EPS:
                cur["lines"].append(ln)
                cur["bbox"] = [min(cur["bbox"][0], bb[0]),
                               min(cur["bbox"][1], bb[1]),
                               max(cur["bbox"][2], bb[2]),
                               max(cur["bbox"][3], bb[3])]
                merged = True
        if not merged:
            if cur is not None:
                blocks.append(cur)
            cur = {"bbox": list(bb), "lines": [ln]}
        prev_bb = list(bb)
    if cur is not None:
        blocks.append(cur)
    return blocks


def detect_columns(body_blocks, mediabox):
    """Decide single vs two-column for a set of body blocks on one page."""
    if not body_blocks or body_blocks[0].get("bbox") is None:
        return {"layout": "unknown", "mid": None,
                "left": [], "right": [], "full": []}
    x0 = mediabox[0] if mediabox else 0.0
    x1 = mediabox[2] if mediabox else 612.0
    usable = x1 - x0
    mid = (x0 + x1) / 2.0
    left, right, full = [], [], []
    for b in body_blocks:
        bx = b["bbox"]
        w = bx[2] - bx[0]
        if w > FULL_W_FRAC * usable:
            full.append(b)
        elif bx[2] <= mid + COL_EPS:
            left.append(b)
        elif bx[0] >= mid - COL_EPS:
            right.append(b)
        else:
            full.append(b)  # straddles the midline: treat as full-width
    two_col = len(left) >= MIN_BLOCKS_2COL and len(right) >= MIN_BLOCKS_2COL
    layout = "two-column" if two_col else "single-column"
    return {"layout": layout, "mid": mid,
            "left": left, "right": right, "full": full}


def page_reading_order(body_blocks, mediabox, layout_info):
    """Reading order within one page: full-width bands split vertical zones;
    inside a zone, left column top-to-bottom then right column."""
    ordered = []
    col = layout_info
    full_sorted = sorted(col["full"],
                         key=lambda b: -b["bbox"][3])
    zones = []
    body = list(col["left"]) + list(col["right"])
    if not body:
        for f in full_sorted:
            ordered.append(f)
        return ordered
    body.sort(key=lambda b: -b["bbox"][3])
    # build zones between full-width blocks (top -> bottom)
    top = max((b["bbox"][3] for b in body), default=None)
    boundaries = []  # y0 of each full block, descending
    for f in full_sorted:
        boundaries.append(f["bbox"][1])
    zone_edges = [None] + boundaries + [None]  # edges from top to bottom
    used = set()
    zones_spec = []
    for i in range(len(zone_edges) - 1):
        hi, lo = zone_edges[i], zone_edges[i + 1]
        if hi is None and lo is None:
            zone_body = body
        elif hi is None:
            zone_body = [b for b in body if b["bbox"][3] > lo]
        elif lo is None:
            zone_body = [b for b in body if b["bbox"][1] <= hi]
        else:
            zone_body = [b for b in body if b["bbox"][1] <= hi and b["bbox"][3] > lo]
        zone_body = [b for b in zone_body if id(b) not in used]
        for b in zone_body:
            used.add(id(b))
        zones_spec.append(("zone", zone_body))
        if i < len(boundaries):
            f = full_sorted[i]
            zones_spec.append(("full", [f]))
    # zone 0 edge case: when the top full-width band sits below some column
    # blocks, those blocks land in the first zone automatically.
    for kind, members in zones_spec:
        if kind == "full":
            ordered.extend(members)
            continue
        if not members:
            continue
        if col["layout"] == "two-column":
            l = sorted([b for b in members if b in col["left"]],
                       key=lambda b: -b["bbox"][3])
            r = sorted([b for b in members if b in col["right"]],
                       key=lambda b: -b["bbox"][3])
            ordered.extend(l)
            ordered.extend(r)
        else:
            ordered.extend(sorted(members, key=lambda b: -b["bbox"][3]))
    return ordered


def repair_hyphens(block):
    """Re-join line-end hyphenation inside one block; count repairs."""
    lines = [d["text"] if isinstance(d, dict) else d
             for d in block.get("lines", [])]
    joined, repairs = [], 0
    buf = ""
    for ln in lines:
        t = ln.rstrip()
        if buf and buf.endswith("-") and t and t[0].islower():
            buf = buf[:-1] + t
            repairs += 1
        elif buf:
            joined.append(buf)
            buf = t
        else:
            buf = t
    if buf:
        joined.append(buf)
    return joined, repairs


def build_blocks(rec):
    """Full pipeline: bands -> blocks -> per-page order -> block records."""
    # pass 1: bucket lines per page into top-band / bottom-band / rest
    buckets = []
    for page in rec["pages"]:
        mb = page.get("mediabox") or [0, 0, 612, 792]
        height = mb[3] - mb[1]
        top, bottom, rest = [], [], []
        for ln in page["lines"]:
            bb = ln.get("bbox")
            if bb and bb[1] > BAND_TOP_FRAC * height:
                top.append(ln)
            elif bb and bb[3] < BAND_BOT_ABS:
                bottom.append(ln)
            else:
                rest.append(ln)
        buckets.append({"top": top, "bottom": bottom, "rest": rest,
                        "page": page})
    # pass 2: a top-band line is a header only if its text repeats on >=2
    # pages (page-1 titles stay in the body)
    top_pages = {}
    for b in buckets:
        for ln in b["top"]:
            t = orderlib_norm(ln["text"])
            top_pages.setdefault(t, set()).add(b["page"]["page"])
    repeated = {t for t, ps in top_pages.items() if len(ps) >= 2}
    blocks = []
    pages_meta = []
    for b in buckets:
        page = b["page"]
        headers = [ln for ln in b["top"] if orderlib_norm(ln["text"]) in repeated]
        body_lines = [ln for ln in b["rest"]] + \
            [ln for ln in b["top"] if orderlib_norm(ln["text"]) not in repeated]
        # draw order is NOT reading order: position-sort so lines never
        # merge across the page (a top-of-page line appended last would
        # otherwise weld onto the bottom column block)
        body_lines.sort(key=_line_sort_key)
        headers.sort(key=_line_sort_key)
        footers = b["bottom"]
        footers.sort(key=_line_sort_key)
        pages_meta.append({"page": page["page"], "mediabox": page["mediabox"],
                           "n_header": len(headers) and len(
                               group_lines_to_blocks(headers)),
                           "n_footer": len(group_lines_to_blocks(footers)),
                           "n_body": len(group_lines_to_blocks(body_lines))})
        for kind, lines_list in (("header", headers), ("body", body_lines),
                                 ("footer", footers)):
            for g in group_lines_to_blocks(lines_list):
                lines_repaired, repairs = repair_hyphens(g)
                text = nfc(norm(" ".join(lines_repaired)))
                sizes = [ln.get("font_size") for ln in g["lines"]
                         if isinstance(ln, dict) and ln.get("font_size")]
                blocks.append({"page": page["page"],
                               "bbox": g.get("bbox"),
                               "band": kind,
                               "text": text,
                               "raw_lines": [d["text"] for d in g["lines"]],
                               "font_size": max(sizes) if sizes else None,
                               "hyphen_repairs": repairs})
    body_blocks = [b for b in blocks if b["band"] == "body"]
    other_blocks = [b for b in blocks if b["band"] != "body"]
    for i, b in enumerate(other_blocks, 1):
        b["id"] = "p%02d-%s%02d" % (b["page"], b["band"][0], i)
    for pi, page in enumerate(rec["pages"], 1):
        layout = detect_columns([b for b in body_blocks if b["page"] == pi],
                                page.get("mediabox"))
        ordered = page_reading_order([b for b in body_blocks if b["page"] == pi],
                                     page.get("mediabox"), layout)
        page["_layout"] = layout
        page["_ordered"] = ordered
    counter = {}
    for pi, page in enumerate(rec["pages"], 1):
        for blk in page["_ordered"]:
            counter[pi] = counter.get(pi, 0) + 1
            blk["id"] = "p%02d-b%02d" % (pi, counter[pi])
            blk["layout"] = page["_layout"]["layout"]
            blk["col"] = col_of(blk, page["_layout"])
    all_ordered = [blk for p in rec["pages"] for blk in p["_ordered"]]
    body_seq = list(all_ordered)
    for prev, nxt in zip(body_seq, body_seq[1:]):
        if prev["band"] != "body" or nxt["band"] != "body":
            continue
        if not TERMINAL.search(prev["text"]) and \
                nxt["text"][:1].islower():
            prev["continuation_to"] = nxt["id"]
        else:
            prev.setdefault("continuation_to", None)
    for blk in body_seq:
        blk.setdefault("continuation_to", None)
    order = {}
    for pi, page in enumerate(rec["pages"], 1):
        ids = [blk["id"] for blk in page["_ordered"]]
        ids += [blk["id"] for blk in other_blocks if blk["page"] == pi]
        order[str(pi)] = ids
    layouts = {str(p["page"]): p["_layout"]["layout"] for p in rec["pages"]}
    # document order for downstream structure parsing: body blocks follow
    # the recovered reading order; bands trail their page
    pos = {}
    for pi, ids in order.items():
        for rank, bid in enumerate(ids):
            pos[bid] = (int(pi), rank)
    blocks.sort(key=lambda blk: pos.get(blk["id"], (blk["page"], 10 ** 6)))
    return {"blocks": blocks, "order": order, "layouts": layouts,
            "pages_meta": pages_meta,
            "headers_repeated": repeated_headers(
                [orderlib_norm(ln["text"]) for b in buckets
                 for ln in b["top"] if orderlib_norm(ln["text"]) in repeated])}


def col_of(block, layout):
    if block["band"] != "body" or block.get("bbox") is None:
        return None
    if layout["layout"] == "unknown":
        return None
    if block in layout["full"]:
        return "full"
    if block in layout["left"]:
        return "left"
    if block in layout["right"]:
        return "right"
    return "full"


def repeated_headers(header_texts):
    texts = [t for t in header_texts if t]
    return len(texts) >= 2 and len(set(texts)) == 1
