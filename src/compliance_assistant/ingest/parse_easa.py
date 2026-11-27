"""Parse EASA AI Concept Papers (Issue 2, proposed Issue 03) into section and objective chunks.

Sections come from the PDF bookmarks; ids are rebuilt as "C.3.1.2" (chapter letter + number).
Objectives and anticipated MOCs become their own chunks: "Objective DA-01", "MOC DA-01".
"""

import re
from pathlib import Path

import pymupdf

from compliance_assistant.ingest.chunk_schema import Chunk

DOCS = {
    "easa_cp2": ("EASA AI Concept Paper Issue 02 (Level 1 and 2 ML applications)", False),
    "easa_cp3": ("EASA AI Concept Paper Proposed Issue 03 (June 2026, not binding)", True),
}
MAX_CHARS = 1500  # ponytail: greedy paragraph packing; bge-small truncates beyond ~512 tokens

BOILERPLATE = re.compile(
    r"^(Confirm the revision status|.*All rights reserved\. ISO|EASA Concept Paper: guidance for"
    r"|Proprietary document\. Copies|Page \d+ of \d+$|(Proposed )?Issue \d+$|An agency of the)"
)
LETTER = re.compile(r"^([A-Z])\.\s")  # "C. AI trustworthiness guidelines"
NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.\s")  # "3.1.2. Requirements ..."
# DA-01, SU-LM-14, SUR-DA-11, R-MDP-03-4, DM-02-SL
OBJ_ID = r"[A-Z]{1,4}(?:-[A-Z]{1,4})*-\d{2}(?:-[A-Z0-9]+)?"
OBJ = re.compile(rf"^(Objective|Anticipated MOC)\s+({OBJ_ID})\b(\s*:)?", re.MULTILINE)
OBJ_REF = re.compile(rf"\b(?:Objectives?|MOC)\s+({OBJ_ID})\b")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def page_texts(doc: pymupdf.Document) -> list[str]:
    return [
        "\n".join(ln for ln in p.get_text().splitlines() if not BOILERPLATE.match(ln.strip()))
        for p in doc
    ]


def sections(doc: pymupdf.Document) -> list[tuple[str, str, int]]:
    """(section_id, title, page) from bookmarks, rebuilding the chapter letter prefix."""
    out, letter = [], ""
    for level, title, page in doc.get_toc():
        title = clean(title)
        if level < 2 or page < 1:
            continue
        if m := LETTER.match(title):
            letter = m.group(1)
            out.append((letter, title, page))
        elif (m := NUMBER.match(title)) and letter:
            out.append((f"{letter}.{m.group(1)}", title, page))
    return out


def heading_pattern(title: str) -> re.Pattern:
    # First words of the title, allowing line wraps and odd glyphs (e.g. en dashes).
    # The number may be glued to the first word ("3.1.10.Verification" in Issue 02).
    num, *words = re.split(r"\s+", title)[:4]
    return re.compile(r"^\s*" + re.escape(num) + r"\s*" + r"\s+".join(map(re.escape, words)), re.MULTILINE)


def pack(text: str) -> list[str]:
    paras = [clean(p) for p in re.split(r"\n\s*\n", text) if clean(p)]
    parts, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > MAX_CHARS:
            parts.append(cur)
            cur = ""
        cur = f"{cur} {p}".strip()
    return parts + [cur] if cur else parts


def parse(path: Path, doc_id: str) -> list[Chunk]:
    version, proposed = DOCS[doc_id]
    doc = pymupdf.open(path)
    pages = page_texts(doc)
    stream, starts = "", []  # concatenated text and page start offsets
    for t in pages:
        starts.append(len(stream))
        stream += t + "\n\n"

    def page_at(offset: int) -> int:
        return max(i for i, s in enumerate(starts) if s <= offset) + 1

    # Locate each bookmarked heading in the text, in order.
    located, pos = [], 0
    for sid, title, page in sections(doc):
        m = heading_pattern(title).search(stream, max(pos, starts[page - 1]))
        if m:
            located.append((sid, title, m.start()))
            pos = m.end()

    def make(sid, title, parent, text, offset):
        return Chunk(
            doc_id=doc_id, doc_version=version, section_id=sid, title=title,
            page=page_at(offset), parent_id=parent, text=text, proposed=proposed,
            refs=[f"Objective {r}" for r in dict.fromkeys(OBJ_REF.findall(text))
                  if not sid.endswith(r)],
        )

    # Objectives are also restated in tables and use-case chapters. The defining occurrence is
    # the first one followed by a colon ("Objective EXP-01:"), else the first one at all.
    defining: dict[str, int] = {}
    for m in OBJ.finditer(stream):
        key = f"{m.group(1)} {m.group(2)}"
        if key not in defining or (m.group(3) and not OBJ.match(stream, defining[key]).group(3)):
            defining[key] = m.start()

    chunks: list[Chunk] = []
    for i, (sid, title, start) in enumerate(located):
        end = located[i + 1][2] if i + 1 < len(located) else len(stream)
        body = stream[start:end].split("\n", 1)[1] if "\n" in stream[start:end] else ""
        body_start = end - len(body)
        marks = [
            m for m in OBJ.finditer(body)
            if defining[f"{m.group(1)} {m.group(2)}"] == body_start + m.start()
        ]
        # Free text: everything outside objective / MOC blocks.
        free, cursor = [], 0
        for j, m in enumerate(marks):
            free.append(body[cursor:m.start()])
            block_end = marks[j + 1].start() if j + 1 < len(marks) else len(body)
            block = body[m.start():block_end]
            if m.group(1) == "Objective":  # the objective statement is one paragraph
                block = re.split(r"\n\s*\n", block, maxsplit=1)[0]
            kind = "Objective" if m.group(1) == "Objective" else "MOC"
            chunks.append(make(f"{kind} {m.group(2)}", title, sid, clean(block),
                               body_start + m.start()))
            cursor = m.start() + len(block)
        free.append(body[cursor:])
        for k, part in enumerate(pack("\n\n".join(free))):
            pid = sid if k == 0 else f"{sid} (part {k + 1})"
            # Page of the part itself: find its first words (whitespace-tolerant) in the section.
            lead = r"\s+".join(map(re.escape, part.split()[:8]))
            m = re.compile(lead).search(stream, start, end)
            chunks.append(make(pid, title, sid if k else None, part, m.start() if m else start))
    return chunks
