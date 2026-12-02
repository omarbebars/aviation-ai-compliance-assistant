"""Parse the EU AI Act XHTML (Publications Office / EUR-Lex) into structure-aware chunks."""

import re
import warnings
from pathlib import Path

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from compliance_assistant.ingest.chunk_schema import Chunk

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

DOC_ID = "ai_act"
DOC_VERSION = "Regulation (EU) 2024/1689, OJ L 12.7.2024"
SPLIT_OVER = 2000  # chars; shorter articles/annexes without paragraphs stay one chunk

PARA_ID = re.compile(r"^\d{3}\.\d{3}$")
POINT_LABEL = re.compile(r"^(\([a-z0-9]+\)|\d+(?:\.\d+)*\.)")  # (1), (a), 1., 3.1.
SECTION_HEADING = re.compile(r"^Section\s+([A-Z0-9]+)\b")
NUMBERED_HEADING = re.compile(r"^(\d+)\.\s")  # "1. Schengen Information System"
REF = re.compile(
    r"\bArticles?\s+(\d+)((?:\(\d+\))?)(?:\s+to\s+(\d+))?"  # Article 6(1), Articles 102 to 109
    r"|\bAnnex\s+([IVX]+)\b"
)


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def text_of(el: Tag) -> str:
    return clean(el.get_text(" "))


def find_refs(text: str, self_ids: set[str]) -> list[str]:
    refs = []
    for art, para, art_to, annex in REF.findall(text):
        if annex:
            refs.append(f"Annex {annex}")
        elif art_to:
            refs += [f"Art. {n}" for n in range(int(art), int(art_to) + 1)]
        else:
            refs.append(f"Art. {art}{para}")
    return [r for r in dict.fromkeys(refs) if r not in self_ids]


def make(section_id: str, title: str, parent: str | None, text: str) -> Chunk:
    return Chunk(
        doc_id=DOC_ID,
        doc_version=DOC_VERSION,
        section_id=section_id,
        title=title,
        page=None,
        parent_id=parent,
        text=text,
        refs=find_refs(text, {section_id, parent}),
    )


def split_points(container: Tag, base_id: str, title: str) -> list[Chunk]:
    """Split a long article or annex into one chunk per numbered point (table).

    Ids follow legal citation style: "Art. 3 point (1)", "Annex III point 1",
    "Annex VII point 3.1", "Annex X point 1(a)", "Annex I Section B point 20".
    Free text belongs to the current numbered heading, or to the container itself.
    """
    parts: dict[str, list[str]] = {}  # sid -> texts, insertion-ordered
    section, heading = "", ""
    for child in container.find_all(recursive=False):
        cls = (child.get("class") or [""])[0]
        if cls in ("oj-ti-art", "oj-doc-ti", "eli-title"):
            continue
        txt = text_of(child)
        if cls == "oj-ti-grseq-1":
            if m := SECTION_HEADING.match(txt):
                section, heading = f" Section {m.group(1)}", ""
            elif m := NUMBERED_HEADING.match(txt):
                heading = m.group(1)
                parts.setdefault(f"{base_id}{section} point {heading}", []).append(txt)
            continue
        m = POINT_LABEL.match(txt) if child.name == "table" else None
        if m:
            label = m.group(1).rstrip(".")
            if label.startswith("(") and heading:
                label = heading + label
            parts.setdefault(f"{base_id}{section} point {label}", []).append(txt)
        else:
            key = f"{base_id}{section} point {heading}" if heading else f"{base_id}{section}"
            parts.setdefault(key, []).append(txt)
    return [
        make(sid, title, None if sid == base_id else base_id, " ".join(texts))
        for sid, texts in parts.items()
    ]


def parse(path: Path) -> list[Chunk]:
    soup = BeautifulSoup(path.read_bytes(), "lxml")
    chunks: list[Chunk] = []

    for rct in soup.find_all("div", id=re.compile(r"^rct_\d+$")):
        n = rct["id"].split("_")[1]
        chunks.append(make(f"Recital {n}", f"Recital {n}", None, text_of(rct)))

    for art in soup.find_all("div", id=re.compile(r"^art_\d+$")):
        n = art["id"].split("_")[1]
        art_id = f"Art. {n}"
        title = f"Article {n}: {text_of(art.find(class_='eli-title'))}"
        # Amending articles (e.g. Art. 108 on Reg. 2018/1139) contain the inserted paragraphs
        # of other acts with *their* ids, so only trust ids that start with this article's number.
        own = f"{int(n):03d}."
        paras = [p for p in art.find_all("div", id=PARA_ID) if p["id"].startswith(own)]
        if paras:
            for p in paras:
                num = int(p["id"].split(".")[1])
                chunks.append(make(f"{art_id}({num})", title, art_id, text_of(p)))
        else:
            body = clean(" ".join(text_of(c) for c in art.find_all(recursive=False)[2:]))
            if len(body) <= SPLIT_OVER:
                chunks.append(make(art_id, title, None, body))
            else:
                chunks += split_points(art, art_id, title)

    for anx in soup.find_all("div", id=re.compile(r"^anx_[IVX]+$")):
        roman = anx["id"].split("_")[1]
        heads = anx.find_all("p", class_="oj-doc-ti")
        title = f"Annex {roman}: {text_of(heads[1]) if len(heads) > 1 else ''}"
        body = clean(" ".join(text_of(c) for c in anx.find_all(recursive=False)[len(heads):]))
        if len(body) <= SPLIT_OVER:
            chunks.append(make(f"Annex {roman}", title, None, body))
        else:
            chunks += split_points(anx, f"Annex {roman}", title)

    return chunks
