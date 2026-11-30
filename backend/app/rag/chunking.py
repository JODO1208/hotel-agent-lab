"""Steps 1–3 of the RAG pipeline: load documents, extract text, chunk.

Learning note – why chunk?
Embedding a whole document produces one vector that averages many topics,
so a question about "dogs" would match a long FAQ only weakly. We split each
document into small, self-contained pieces (chunks) and embed each one.

Strategy here:
1. Split by Markdown headings (## …) – sections are natural topic boundaries.
2. Split long sections further by characters, with some overlap so a fact at a
   boundary is not cut in half.
3. Prefix each chunk with "Title › Section" (a contextual header). Without it,
   a chunk like "Wir berechnen 25 EUR pro Nacht" loses what it is about.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

MAX_DOCUMENT_BYTES = 200_000  # guard against accidentally huge/binary files


@dataclass(frozen=True)
class SourceDocument:
    source: str  # file name, e.g. "haustiere.md"
    title: str
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Chunk:
    id: str  # "haustiere.md#2"
    source: str
    title: str
    section: str
    text: str  # what gets embedded (with contextual header)
    content: str  # the raw section text (what we show as a quote)


def load_documents(directory: Path) -> list[SourceDocument]:
    docs = []
    for path in sorted(directory.glob("*.md")):
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            continue
        text = path.read_text(encoding="utf-8")
        # The demo disclaimer line carries no hotel knowledge and would only add retrieval noise.
        text = "\n".join(line for line in text.splitlines() if not line.startswith("Fiktives Demo-Dokument"))
        first = text.lstrip().splitlines()[0] if text.strip() else ""
        title = first[2:].strip() if first.startswith("# ") else path.stem
        docs.append(SourceDocument(source=path.name, title=title, text=text))
    return docs


def chunk_documents(docs: list[SourceDocument], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    header_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "title"), ("##", "section")])
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap, separators=["\n\n", "\n- ", "\n", ". ", " "]
    )
    chunks: list[Chunk] = []
    for doc in docs:
        n = 0
        for part in header_splitter.split_text(doc.text):
            section = part.metadata.get("section", "Allgemein")
            for piece in char_splitter.split_text(part.page_content):
                piece = piece.strip()
                if len(piece) < 40:  # skip fragments like the demo disclaimer line
                    continue
                chunks.append(Chunk(
                    id=f"{doc.source}#{n}", source=doc.source, title=doc.title, section=section,
                    text=f"{doc.title} › {section}\n{piece}", content=piece,
                ))
                n += 1
    return chunks
