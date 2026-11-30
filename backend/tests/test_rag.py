"""RAG pipeline: chunking, vector store, index lifecycle and the lab API."""

import shutil

from app.config import REPO_ROOT
from app.rag.chunking import chunk_documents, load_documents
from app.rag.knowledge_base import KnowledgeBase
from app.rag.vector_store import FaissVectorStore
from tests.fake_model import HashingEmbeddings

KB_DIR = REPO_ROOT / "data" / "knowledge_base"


def test_chunks_have_contextual_header_and_no_disclaimer():
    docs = load_documents(KB_DIR)
    assert len(docs) == 10
    chunks = chunk_documents(docs, chunk_size=700, chunk_overlap=100)
    assert all(c.text.startswith(f"{c.title} › {c.section}\n") for c in chunks)
    assert not any("Fiktives Demo-Dokument" in c.content for c in chunks)
    assert len({c.id for c in chunks}) == len(chunks)
    assert max(len(c.content) for c in chunks) <= 700


def test_vector_store_roundtrip(tmp_path):
    emb = HashingEmbeddings()
    chunks = chunk_documents(load_documents(KB_DIR), 700, 100)
    store = FaissVectorStore(emb.dimension)
    store.add(chunks, emb.embed_documents([c.text for c in chunks]))
    store.save(tmp_path)
    loaded = FaissVectorStore.load(tmp_path)

    best, score = loaded.search(emb.embed_query(chunks[3].text), k=1)[0]
    assert best.id == chunks[3].id and score > 0.99  # identical text -> cosine ~1


def test_index_is_reused_and_rebuilt_when_documents_change(tmp_path):
    docs = tmp_path / "docs"
    shutil.copytree(KB_DIR, docs)
    kb = KnowledgeBase(docs, tmp_path / "vs", HashingEmbeddings(), "hashing-test")
    assert kb.ensure_index().rebuilt is True
    assert kb.ensure_index().rebuilt is False  # unchanged -> loaded from disk

    (docs / "haustiere.md").write_text("# Haustiere\n\n## Katzen\n\nKatzen sind jetzt ebenfalls willkommen, gegen Gebühr.\n",
                                      encoding="utf-8")
    report = kb.ensure_index()
    assert report.rebuilt is True  # changed document -> stale index detected


def test_search_finds_relevant_document(tmp_path):
    kb = KnowledgeBase(KB_DIR, tmp_path / "vs", HashingEmbeddings(), "hashing-test")
    kb.ensure_index()
    result = kb.search("Sind Hunde erlaubt?", k=3, min_score=0.1)
    assert result.results[0].source == "haustiere.md"
    assert result.embed_ms >= 0 and result.search_ms >= 0


def test_min_score_separates_results(tmp_path):
    kb = KnowledgeBase(KB_DIR, tmp_path / "vs", HashingEmbeddings(), "hashing-test")
    kb.ensure_index()
    result = kb.search("Sind Hunde erlaubt?", k=5, min_score=0.99)
    assert result.results == [] and len(result.below_threshold) == 5


def test_rag_lab_api(client):
    status = client.get("/api/rag/status").json()
    assert status["ready"] is True and status["report"]["documents"] == 10
    found = client.get("/api/rag/search", params={"q": "Tiefgarage Stellplätze Parken", "k": 3}).json()
    assert found["results"][0]["source"] == "parken-anreise.md"
    chunks = client.get("/api/rag/documents/haustiere.md/chunks").json()
    assert chunks and all("content" in c for c in chunks)
    assert client.get("/api/rag/documents/..%2F.env/chunks").status_code in (404, 422)
    assert client.get("/api/rag/search", params={"q": "x"}).status_code == 422
