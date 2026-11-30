"""Lab endpoints to inspect and try the RAG pipeline (development only)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel

from app.rag.knowledge_base import IngestReport, KnowledgeBase, SearchResult

lab_router = APIRouter(prefix="/rag", tags=["lab"])


class RagStatus(BaseModel):
    ready: bool
    report: IngestReport | None
    documents: list[dict]
    top_k: int
    min_score: float
    query_instruction: str
    error: str | None = None


def _kb(request: Request) -> KnowledgeBase:
    return request.app.state.knowledge


@lab_router.get("/status", response_model=RagStatus)
def status(request: Request):
    kb, s = _kb(request), request.app.state.settings
    return RagStatus(ready=kb.ready, report=kb.report, documents=kb.documents(), top_k=s.rag_top_k,
                     min_score=s.rag_min_score, query_instruction=s.embedding_query_instruction,
                     error=request.app.state.knowledge_error)


@lab_router.get("/documents/{source}/chunks")
def chunks(request: Request, source: Annotated[str, Path(pattern=r"^[a-z0-9-]+\.md$")]):
    return _kb(request).chunks_of(source)


@lab_router.get("/search", response_model=SearchResult)
def search(
    request: Request,
    q: Annotated[str, Query(min_length=2, max_length=300)],
    k: Annotated[int, Query(ge=1, le=10)] = 5,
):
    kb = _kb(request)
    if not kb.ready:
        raise HTTPException(status_code=503, detail="Knowledge base not indexed (is Ollama running?)")
    return kb.search(q, k=k, min_score=request.app.state.settings.rag_min_score)


@lab_router.post("/reindex", response_model=IngestReport)
def reindex(request: Request):
    try:
        report = _kb(request).ensure_index(force=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="Re-indexing failed (is the embedding model available?)") from exc
    request.app.state.knowledge_error = None
    return report
