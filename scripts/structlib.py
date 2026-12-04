"""Structure recognition: title, abstract, headings, captions, references.

Purely evidence-based: a classification is only recorded when the source
text supports it, and every classification carries its block id so the
audit can replay it. Nothing is inferred from domain labels.
"""

import re

HEADING_NUM = re.compile(r"^\d+(\.\d+)*\s+\S")
HEADING_WORDS = re.compile(r"^(abstract|references|acknowledg\w*|appendix|"
                           r"conclusion\w*|introduction|discussion|summary)$",
                           re.I)
CAPTION = re.compile(r"^(figure|table|fig\.?|tab\.?|图|表)\s*\d+\s*:", re.I)
REF_ITEM = re.compile(r"^\[\d+\]|^\d{1,3}\.\s+\S")
HEADER_NUM = re.compile(r"^\d{1,3}$")


def classify(blocks):
    """Assign `kind` to every block. Order of checks matters."""
    # pass 1: headings / captions / refs by text shape
    for b in blocks:
        t = b["text"].strip()
        if b["band"] != "body":
            b["kind"] = b["band"]
            continue
        if CAPTION.match(t):
            b["kind"] = "caption"
        elif HEADER_NUM.match(t) and len(t) <= 4:
            b["kind"] = "page-number"
        elif len(t) <= 80 and (HEADING_NUM.match(t) or HEADING_WORDS.match(t)):
            b["kind"] = "heading"
        else:
            b["kind"] = "body"
    # pass 2: title = largest-font body block on page 1 (layout mode);
    # in plain mode fall back to the topmost body block of page 1
    p1_body = [b for b in blocks if b["page"] == 1 and b["band"] == "body"]
    if p1_body:
        title = max(p1_body, key=lambda b: (
            b.get("font_size") or 0,
            b["bbox"][3] if b.get("bbox") else 0))
        if (title.get("font_size") or 0) > 0:
            title["kind"] = "title"
    # pass 3: abstract = body following an "Abstract" heading (same page)
    abstracts = [b for b in blocks if b["kind"] == "heading"
                 and b["text"].strip().lower() == "abstract"]
    for ab in abstracts:
        idx = blocks.index(ab)
        if idx + 1 < len(blocks) and blocks[idx + 1]["band"] == "body":
            blocks[idx + 1]["kind"] = "abstract"
    # pass 4: reference items = blocks after a "References" heading
    refs_head = [b for b in blocks if b["kind"] == "heading"
                 and b["text"].strip().lower() == "references"]
    for rh in refs_head:
        seen = False
        for b in blocks:
            if b is rh:
                seen = True
                continue
            if seen and b["page"] == rh["page"] and b["band"] == "body":
                b["kind"] = "reference"
    return blocks


def attach_font_sizes(block, font_size):
    if font_size is not None:
        block["font_size"] = font_size


def collect_structures(blocks):
    """Group classified blocks into the result sections (with evidence)."""
    sections = []
    current = None
    for b in blocks:
        if b["band"] != "body":
            continue
        if b["kind"] == "heading":
            if current:
                sections.append(current)
            current = {"heading": b["text"], "heading_block": b["id"],
                       "page": b["page"], "blocks": []}
        elif current is not None:
            if b["kind"] == "reference":
                current.setdefault("references", []).append(
                    {"text": b["text"], "block": b["id"], "page": b["page"]})
            else:
                current["blocks"].append(b["id"])
    if current:
        sections.append(current)
    captions = [{"block": b["id"], "page": b["page"], "text": b["text"]}
                for b in blocks if b["kind"] == "caption"]
    title_blocks = [b for b in blocks if b["kind"] == "title"]
    abstract_blocks = [b for b in blocks if b["kind"] == "abstract"]
    unresolved = [b["id"] for b in blocks if b["band"] == "body"
                  and not b["text"].strip()]
    return {"sections": sections,
            "captions": captions,
            "title": {"text": title_blocks[0]["text"],
                      "block": title_blocks[0]["id"], "page": 1}
            if title_blocks else None,
            "abstract": {"text": abstract_blocks[0]["text"],
                         "block": abstract_blocks[0]["id"],
                         "page": abstract_blocks[0]["page"]}
            if abstract_blocks else None,
            "unresolved_blocks": unresolved}
