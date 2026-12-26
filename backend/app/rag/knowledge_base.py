"""The hotel knowledge base: the full RAG pipeline in one place.

    load → chunk → embed → store            (ingest, once / when documents change)
    question → embed → search → top chunks  (retrieve, per question)

The generation step (8–10: give chunks to the LLM, answer, cite sources)
happens in the agent: the `search_hotel_knowledge` tool returns the chunks with
their sources, and the model writes the answer from them.

A manifest records what the index was built from (document hashes, embedding
model, chunk settings). If anything changes, the index is rebuilt – a stale
index is a classic, silent RAG bug.
"""

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.embeddings import Embeddings
from pydantic import BaseModel

from app.rag.chunking import chunk_documents, load_documents
from app.rag.vector_store import FaissVectorStore

log = logging.getLogger("hotel_agent_lab.rag")
MANIFEST_FILE = "manifest.json"


class RetrievedChunk(BaseModel):
    id: str
    source: str
    title: str
    section: str
    content: str
    score: float  # cosine similarity, 0..1 (higher = more relevant)


class SearchResult(BaseModel):
    query: str
    results: list[RetrievedChunk]
    below_threshold: list[RetrievedChunk]  # retrieved but filtered out (shown in the lab)
    min_score: float
    embed_ms: float
    search_ms: float


class IngestReport(BaseModel):
    documents: int
    chunks: int
    embedding_model: str
    dimension: int
    load_ms: float
    chunk_ms: float
    embed_ms: float
    store_ms: float
    built_at: str
    rebuilt: bool


class KnowledgeBase:
    def __init__(
        self,
        docs_dir: Path,
        store_dir: Path,
        embeddings: Embeddings,
        embedding_model: str,
        chunk_size: int = 700,
        chunk_overlap: int = 100,
        query_instruction: str = "",
        extra_dir: Path | None = None,
    ):
        self.docs_dir = docs_dir
        self.extra_dir = extra_dir  # Version 12: entries the team added in the app – local data, not part of the repository
        self.store_dir = store_dir
        self.embeddings = embeddings
        self.embedding_model = embedding_model
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.query_instruction = query_instruction
        self.store: FaissVectorStore | None = None
        self.report: IngestReport | None = None
        self._lock = threading.Lock()

    # --- ingest -----------------------------------------------------------------

    def load(self) -> list:
        return load_documents(self.docs_dir) + (load_documents(self.extra_dir) if self.extra_dir and self.extra_dir.is_dir() else [])

    def _fingerprint(self, docs) -> dict:
        return {
            "embedding_model": self.embedding_model,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "documents": {d.source: d.sha256 for d in docs},
        }

    def ensure_index(self, force: bool = False) -> IngestReport:
        """Load the stored index if it matches the documents, otherwise (re)build it."""
        with self._lock:
            t0 = time.perf_counter()
            docs = self.load()
            load_ms = (time.perf_counter() - t0) * 1000
            fingerprint = self._fingerprint(docs)
            manifest_path = self.store_dir / MANIFEST_FILE

            if not force and manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("fingerprint") == fingerprint:
                    try:
                        self.store = FaissVectorStore.load(self.store_dir)
                        self.report = IngestReport(**manifest["report"], rebuilt=False)
                        return self.report
                    except (OSError, ValueError, KeyError) as exc:
                        log.warning("Stored index unusable, rebuilding: %s", exc)

            t1 = time.perf_counter()
            chunks = chunk_documents(docs, self.chunk_size, self.chunk_overlap)
            t2 = time.perf_counter()
            vectors = self.embeddings.embed_documents([c.text for c in chunks]) if chunks else []
            t3 = time.perf_counter()
            dimension = len(vectors[0]) if vectors else 1
            store = FaissVectorStore(dimension)
            store.add(chunks, vectors)
            store.save(self.store_dir)
            t4 = time.perf_counter()

            report = IngestReport(
                documents=len(docs), chunks=len(chunks), embedding_model=self.embedding_model, dimension=dimension,
                load_ms=round(load_ms, 1), chunk_ms=round((t2 - t1) * 1000, 1), embed_ms=round((t3 - t2) * 1000, 1),
                store_ms=round((t4 - t3) * 1000, 1), built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                rebuilt=True,
            )
            manifest_path.write_text(json.dumps({
                "fingerprint": fingerprint, "report": report.model_dump(exclude={"rebuilt"}),
            }, indent=1), encoding="utf-8")
            self.store, self.report = store, report
            log.info("Knowledge base built: %s documents, %s chunks", len(docs), len(chunks))
            return report

    # --- retrieve -----------------------------------------------------------------

    @property
    def ready(self) -> bool:
        return self.store is not None and len(self.store) > 0

    def search(self, query: str, k: int = 4, min_score: float = 0.0) -> SearchResult:
        if not self.ready:
            raise RuntimeError("Knowledge base is not indexed yet")
        t0 = time.perf_counter()
        vector = self.embeddings.embed_query(self.query_instruction + query)
        t1 = time.perf_counter()
        hits = self.store.search(vector, k)
        t2 = time.perf_counter()
        retrieved = [
            RetrievedChunk(id=c.id, source=c.source, title=c.title, section=c.section, content=c.content,
                           score=round(score, 4))
            for c, score in hits
        ]
        return SearchResult(
            query=query,
            results=[r for r in retrieved if r.score >= min_score],
            below_threshold=[r for r in retrieved if r.score < min_score],
            min_score=min_score,
            embed_ms=round((t1 - t0) * 1000, 1),
            search_ms=round((t2 - t1) * 1000, 2),
        )

    def documents(self) -> list[dict]:
        if not self.store:
            return []
        counts: dict[str, dict] = {}
        for c in self.store.chunks:
            entry = counts.setdefault(c.source, {"source": c.source, "title": c.title, "chunks": 0, "sections": []})
            entry["chunks"] += 1
            if c.section not in entry["sections"]:
                entry["sections"].append(c.section)
        return list(counts.values())

    def chunks_of(self, source: str) -> list[dict]:
        if not self.store:
            return []
        return [{"id": c.id, "section": c.section, "content": c.content, "chars": len(c.content)}
                for c in self.store.chunks if c.source == source]
