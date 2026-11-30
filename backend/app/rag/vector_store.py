"""Step 5–7 of the RAG pipeline: store embeddings and search them.

Learning note – what is a vector store?
Each chunk becomes a vector (here 1024 numbers). Texts with similar meaning
get vectors that point in similar directions. A vector store keeps
(1) an index of these vectors for fast nearest-neighbour search and
(2) the original chunks plus metadata, so a hit can be turned back into text.

We use FAISS for (1) and a JSON file for (2). Vectors are L2-normalised, so the
inner product equals the *cosine similarity*: 1.0 = same direction, ~0 = unrelated.
`IndexFlatIP` compares the query with every vector (exact search) – perfect for
a few hundred chunks. Millions of vectors would call for approximate indexes.
"""

import json
from dataclasses import asdict
from pathlib import Path

import faiss
import numpy as np

from app.rag.chunking import Chunk


def _normalise(vectors: list[list[float]]) -> np.ndarray:
    arr = np.asarray(vectors, dtype="float32")
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    faiss.normalize_L2(arr)
    return arr


class FaissVectorStore:
    INDEX_FILE = "index.faiss"
    CHUNKS_FILE = "chunks.json"

    def __init__(self, dimension: int):
        self.index = faiss.IndexFlatIP(dimension)
        self.chunks: list[Chunk] = []

    @property
    def dimension(self) -> int:
        return self.index.d

    def __len__(self) -> int:
        return len(self.chunks)

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        self.index.add(_normalise(vectors))
        self.chunks.extend(chunks)

    def search(self, query_vector: list[float], k: int) -> list[tuple[Chunk, float]]:
        if not self.chunks:
            return []
        scores, ids = self.index.search(_normalise(query_vector), min(k, len(self.chunks)))
        return [(self.chunks[i], float(s)) for s, i in zip(scores[0], ids[0], strict=True) if i >= 0]

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / self.INDEX_FILE))
        (directory / self.CHUNKS_FILE).write_text(
            json.dumps([asdict(c) for c in self.chunks], ensure_ascii=False, indent=1), encoding="utf-8"
        )

    @classmethod
    def load(cls, directory: Path) -> "FaissVectorStore":
        index = faiss.read_index(str(directory / cls.INDEX_FILE))
        store = cls(index.d)
        store.index = index
        store.chunks = [Chunk(**c) for c in json.loads((directory / cls.CHUNKS_FILE).read_text(encoding="utf-8"))]
        if store.index.ntotal != len(store.chunks):
            raise ValueError("Vector store is corrupt: index and chunk list differ in size")
        return store
