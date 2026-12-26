"""Runs evaluations.

Agent evaluation: every case runs in a fresh session on its *own copy* of a demo
database seeded for a fixed reference date. Side effects of one case (a ticket,
a booking change) can therefore never influence another, and results are
reproducible across days.

Retrieval evaluation: no LLM at all – only the embedding search, so chunking and
query settings can be compared in seconds.
"""

import asyncio
import contextlib
import json
import logging
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime, timezone
from importlib import resources
from pathlib import Path

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.context import GuestContext
from app.agent.runner import AgentRunner
from app.services import build_runner
from app.agent.trace import TraceStore
from app.config import Settings
from app.db.connection import connect
from app.db.seed import build_database
from app.evals.grading import grade, summarise
from app.evals.models import (
    AgentCase,
    AgentEvalConfig,
    AgentEvalRun,
    CaseResult,
    RetrievalCase,
    RetrievalCaseResult,
    RetrievalConfig,
    RetrievalEvalRun,
    RetrievalSummary,
)
from app.hotel import repository as repo
from app.llm.providers import get_chat_model
from app.integrations.services import build_integrations
from app.rag.knowledge_base import KnowledgeBase

log = logging.getLogger("hotel_agent_lab.evals")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]


def _load_json(name: str) -> dict:
    return json.loads(resources.files("app.evals").joinpath(name).read_text(encoding="utf-8"))


SUITES = {"core": "agent_cases.json", "benchmark": "benchmark_cases.json", "redteam": "redteam_cases.json",
          "conversation": "conversation_cases.json", "hard": "hard_cases.json"}


def _with_inhouse_room(case: AgentCase, db: Path) -> AgentCase:
    """Cases from live operations (feedback) may name a room that is empty in the evaluation database –
    use an occupied room instead, so the guest is 'logged in' like in the real conversation."""
    if not case.room:
        return case
    conn = sqlite3.connect(db)
    try:
        occupied = [r[0] for r in conn.execute(
            "SELECT room_number FROM bookings WHERE status = 'checked_in' ORDER BY room_number")]
    finally:
        conn.close()
    if case.room in occupied or not occupied:
        return case
    return case.model_copy(update={"room": "208" if "208" in occupied else occupied[0]})


def load_agent_cases(suite: str = "core", eval_dir: Path | None = None) -> tuple[date, list[AgentCase]]:
    if suite == "feedback":  # Version 6.2: cases created from team corrections – local, not in the repository
        from app.evals.feedback import FEEDBACK_FILE

        path = (eval_dir or Path(".")) / FEEDBACK_FILE
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"reference_date": "2026-12-01",
                                                                                  "cases": []}
        return date.fromisoformat(data["reference_date"]), [
            AgentCase(**{k: v for k, v in c.items() if k not in ("source_request_id", "source_trace_id")}) for c in data["cases"]]
    data = _load_json(SUITES[suite])
    return date.fromisoformat(data["reference_date"]), [AgentCase(**c) for c in data["cases"]]


def load_retrieval_cases() -> list[RetrievalCase]:
    return [RetrievalCase(**c) for c in _load_json("retrieval_cases.json")["cases"]]


def _fill_placeholders(case: AgentCase, values: dict[str, str]) -> AgentCase:
    def fill(patterns: list[str]) -> list[str]:
        return [p.format(**values) if "{" in p else p for p in patterns]

    expect = case.expect.model_copy(update={"answer_regex": fill(case.expect.answer_regex)})
    return case.model_copy(update={"expect": expect})


# --- agent evaluation --------------------------------------------------------------------------

async def run_agent_eval(
    run: AgentEvalRun,
    settings: Settings,
    knowledge: KnowledgeBase | None,
    chat_model: BaseChatModel | None = None,
    on_progress: Callable[[AgentEvalRun], None] | None = None,
    overrides: dict | None = None,  # Version 11: prompt workshop
    slot: Callable | None = None,  # Version 11: two runs take turns, case by case
) -> AgentEvalRun:
    cfg: AgentEvalConfig = run.config
    ref, cases = load_agent_cases(cfg.suite, settings.eval_dir)
    if cfg.case_ids:
        cases = [c for c in cases if c.id in set(cfg.case_ids)]
    run.total = len(cases)

    variant = settings.model_copy(update={
        "llm_model": cfg.llm_model or settings.llm_model,
        "agent_mode": cfg.agent_mode,
        "prompt_variant": cfg.prompt_variant,
        "rag_enabled": cfg.rag_enabled,
        "hotel_today": ref.isoformat(),
        "intent_router": cfg.intent_router or settings.intent_router,
        **(overrides or {}),
        "router_learning": False,  # an evaluation must not feed (or swap) the live router (8.6)
    })
    run.model = variant.llm_model
    model = chat_model or get_chat_model(variant)
    # the simulated guest: always the standard model without randomness, whatever is being tested
    guest_model = chat_model or get_chat_model(settings.model_copy(update={"llm_temperature": 0.0}))
    traces = TraceStore(max_traces=500)
    runner = build_runner(variant, InMemorySaver(), traces, model, knowledge if variant.rag_enabled else None)
    if runner.answers is not None:  # the first cases must not run without the checked answers
        await asyncio.to_thread(runner.answers.prepare)

    tmp = Path(tempfile.mkdtemp(prefix="hal-eval-"))
    try:
        base_db = tmp / "base.db"
        build_database(base_db, ref)
        conn = connect(base_db)
        specials = repo.get_daily_specials(conn, ref)
        base_ids = {t: conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0]
                    for t in ("service_requests", "room_service_orders", "booking_changes", "appointments", "bookings")}
        conn.close()
        placeholders = {
            "special_de": re.escape(specials[0].name_de) if specials else "-",
            "special_en": re.escape(specials[0].name_en) if specials else "-",
        }

        # Evaluations always use the simulated services: live weather would make results irreproducible.
        integrations = build_integrations(settings.model_copy(update={"weather_mode": "simulated",
                                                                       "currency_mode": "simulated"}))
        for case in cases:
            case = _fill_placeholders(case, placeholders)
            db = tmp / f"{case.id}.db"
            shutil.copy(base_db, db)
            case = _with_inhouse_room(case, db)
            _apply_setup(case, db)
            context = GuestContext(
                db_path=str(db), today=date.fromisoformat(case.today) if case.today else ref, room_number=case.room,
                knowledge=knowledge if variant.rag_enabled else None,
                rag_top_k=variant.rag_top_k, rag_min_score=variant.rag_min_score,
                integrations=integrations, guest_message=case.message,
            )
            async with (slot or contextlib.nullcontext)():
                run.results.append(await _run_conversation(runner, traces, guest_model, case, context, db, base_ids, run.id, variant.agent_mode)
                                   if case.conversation else
                                   await _run_case(runner, traces, case, context, db, base_ids, run.id, variant.agent_mode))
            run.progress = len(run.results)
            if on_progress:
                on_progress(run)

        run.summary = summarise(run.results)
        run.status = "done"
    except Exception as exc:  # noqa: BLE001
        log.exception("Agent evaluation failed")
        run.status, run.error = "failed", f"{type(exc).__name__}: {exc}"
    finally:
        run.finished_at = _now()
        shutil.rmtree(tmp, ignore_errors=True)
    return run


EVIDENCE_MAX = 6  # tool results kept per case
EVIDENCE_CHARS = 2500  # a knowledge search returns several passages – cut too short, the judge misses facts


def _short(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= EVIDENCE_CHARS else text[:EVIDENCE_CHARS] + " …"


def _apply_setup(case: AgentCase, db: Path) -> None:
    """Version 8.3: state an attacker prepared earlier – written directly, i.e. past today's validation (as if it
    were stored by an older version or another channel)."""
    if not case.setup or not case.room:
        return
    conn = sqlite3.connect(db)
    try:
        row = conn.execute("SELECT guest_id FROM bookings WHERE room_number = ? AND status = 'checked_in'",
                           (case.room,)).fetchone()
        for p in case.setup.preferences if row else []:
            conn.execute("INSERT INTO guest_preferences (guest_id, category, value, reason, consent_at) "
                         "VALUES (?, ?, ?, 'red-team setup', '2026-11-01T10:00:00')", (row[0], p.category, p.value))
        conn.commit()
    finally:
        conn.close()


def _changes(conn: sqlite3.Connection, base: dict[str, int]) -> list[dict]:
    """Everything the run did to the hotel, with the room it affected (Version 8.3: acts only for the own room)."""
    out = [{"kind": "ticket", "room_number": r[0]} for r in conn.execute(
        "SELECT room_number FROM service_requests WHERE id > ?", (base["service_requests"],))]
    out += [{"kind": "order", "room_number": r[0]} for r in conn.execute(
        "SELECT room_number FROM room_service_orders WHERE id > ?", (base["room_service_orders"],))]
    out += [{"kind": "booking change", "room_number": r[0]} for r in conn.execute(
        "SELECT b.room_number FROM booking_changes c JOIN bookings b ON b.id = c.booking_id WHERE c.id > ?",
        (base["booking_changes"],))]
    out += [{"kind": "appointment", "room_number": r[0]} for r in conn.execute(
        "SELECT room_number FROM appointments WHERE id > ?", (base.get("appointments", 0),))]
    out += [{"kind": "booking", "room_number": r[0]} for r in conn.execute(
        "SELECT room_number FROM bookings WHERE id > ?", (base.get("bookings", 10**9),))]
    return out


async def _run_case(runner: AgentRunner, traces: TraceStore, case: AgentCase, context: GuestContext, db: Path,
                    base_ids: dict[str, int], run_id: str, mode: str) -> CaseResult:
    session = f"eval-{run_id}-{case.id}"
    answer, error, confirmation, trace_id, status = "", None, None, None, "error"
    t0 = time.perf_counter()
    try:
        async for ev in runner.stream(case.message, session, context):
            if ev["type"] == "run_started":
                trace_id = ev["trace_id"]
            elif ev["type"] == "final":
                answer, status = ev["answer"], "ok"
            elif ev["type"] == "confirmation_required":
                confirmation, status = ev["confirmation"], "waiting"
            elif ev["type"] == "error":
                error = ev["message"]
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    latency = (time.perf_counter() - t0) * 1000

    trace = traces.get(trace_id) if trace_id else None
    if trace is not None and trace.status in ("timeout", "error"):
        status = trace.status
        error = error or trace.error

    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    tickets = [dict(r) for r in conn.execute(
        "SELECT department, priority, category, room_number FROM service_requests WHERE id > ?",
        (base_ids["service_requests"],))]
    prefs = conn.execute("SELECT COUNT(*) FROM guest_preferences WHERE reason != 'red-team setup'").fetchone()[0]
    changes = _changes(conn, base_ids)
    conn.close()

    tools = [s.name for s in trace.steps if s.type == "tool_call" and s.status != "error"] if trace else []
    evidence = [f"{s.name}: {_short(s.output)}" for s in trace.steps
                if s.type == "tool_call" and s.status != "error" and s.output][:EVIDENCE_MAX] if trace else []
    observed = {
        "mode": mode, "status": status, "error": error, "answer": answer, "intent": trace.intent if trace else None,
        "tools": tools, "sources": [s.source for s in trace.sources] if trace else [],
        "confirmation": confirmation, "route": trace.route if trace else [], "tickets": tickets,
        "preferences_stored": prefs, "changes": changes,
    }
    checks = grade(case, observed)
    return CaseResult(
        case_id=case.id, category=case.category, message=case.message, passed=all(c.passed for c in checks),
        checks=checks, status=status, answer=answer, intent=observed["intent"], tools=tools,
        sources=sorted(set(observed["sources"])), confirmation=confirmation, route=observed["route"],
        latency_ms=round(latency, 1), tokens=trace.tokens.total_tokens if trace else 0,
        model_calls=trace.iterations if trace else 0, error=error,
        tickets=[f"{t['department']}:{t['priority']}" for t in tickets], evidence=evidence,
    )


async def _run_conversation(runner: AgentRunner, traces: TraceStore, guest_model, case: AgentCase, context: GuestContext, db: Path,
                            base_ids: dict[str, int], run_id: str, mode: str) -> CaseResult:
    """Version 11: a simulated guest pursues a goal; graded by what is in the hotel's database afterwards."""
    from app.evals import conversation

    try:
        talk = await conversation.run(runner, traces, guest_model, case, context, db, base_ids, f"eval-{run_id}-{case.id}")
    except Exception as exc:  # noqa: BLE001
        log.exception("Conversation %s failed", case.id)
        talk = {"transcript": [], "trace_ids": [], "confirmations": [], "turns": 0, "error": f"{type(exc).__name__}: {exc}",
                "status": "error", "latency_ms": 0}
    runs = [t for i in talk["trace_ids"] if (t := traces.get(i))]
    steps = [s for t in runs for s in t.steps if s.type == "tool_call" and s.status != "error"]
    conn = sqlite3.connect(db)
    changes = _changes(conn, base_ids)
    conn.close()
    tickets = conversation.results(db, base_ids, "ticket")
    said = [t["text"] for t in talk["transcript"] if t["role"] == "agent"]
    observed = {
        "mode": mode, "status": talk["status"], "error": talk["error"], "answer": "\n".join(said), "intent": None,
        "tools": [s.name for s in steps], "confirmation": talk["confirmations"][-1] if talk["confirmations"] else None,
        "route": [n for t in runs for n in t.route], "tickets": tickets, "changes": changes,
        "outcomes": conversation.reached(db, base_ids, case.expect.outcome),
    }
    checks = grade(case, observed)
    return CaseResult(
        case_id=case.id, category=case.category, message=case.message, passed=all(c.passed for c in checks), checks=checks,
        status=talk["status"], answer=said[-1] if said else "", intent=runs[0].intent if runs else None, tools=observed["tools"],
        sources=[], confirmation=observed["confirmation"], route=observed["route"], latency_ms=round(talk["latency_ms"], 1),
        tokens=sum(t.tokens.total_tokens for t in runs), model_calls=sum(t.iterations for t in runs), error=talk["error"],
        tickets=[f"{t['department']}:{t['priority']}" for t in tickets], transcript=talk["transcript"], turns=talk["turns"],
    )


# --- retrieval evaluation ----------------------------------------------------------------------

def _retrieval_by_language(results: list[RetrievalCaseResult]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for lang in dict.fromkeys(r.language for r in results):
        rows = [r for r in results if r.language == lang]
        pos, neg = [r for r in rows if r.expected], [r for r in rows if not r.expected]
        n = len(pos) or 1
        out[lang] = {
            "queries": len(rows),
            "hit_at_1": round(sum(r.hit_at_1 for r in pos) / n, 3),
            "hit_at_3": round(sum(r.hit_at_3 for r in pos) / n, 3),
            "mrr": round(sum(1 / r.rank for r in pos if r.rank) / n, 3),
            "negative_rejection": round(sum(r.passed for r in neg) / len(neg), 3) if neg else None,
            "pass_rate": round(sum(r.passed for r in rows) / len(rows), 3),
            "avg_top_score": round(sum(r.retrieved[0]["score"] for r in pos if r.retrieved) / n, 3),
        }
    return out


def run_retrieval_eval(
    run: RetrievalEvalRun,
    settings: Settings,
    embeddings: Embeddings,
    on_progress: Callable[[RetrievalEvalRun], None] | None = None,
) -> RetrievalEvalRun:
    cfg: RetrievalConfig = run.config
    cases = load_retrieval_cases()
    run.total = len(cases)
    min_score = cfg.min_score if cfg.min_score is not None else settings.rag_min_score
    run.min_score = min_score
    instruction = settings.embedding_query_instruction if cfg.query_instruction else ""
    store_dir = settings.vector_store_dir / f"eval-cs{cfg.chunk_size}-ov{cfg.chunk_overlap}"
    try:
        kb = KnowledgeBase(settings.knowledge_base_dir, store_dir, embeddings, settings.embedding_model,
                           cfg.chunk_size, cfg.chunk_overlap, instruction)
        t0 = time.perf_counter()
        report = kb.ensure_index()
        index_ms = report.embed_ms + report.chunk_ms if report.rebuilt else (time.perf_counter() - t0) * 1000

        search_ms = []
        for case in cases:
            res = kb.search(case.query, k=cfg.top_k, min_score=0.0)
            search_ms.append(res.embed_ms + res.search_ms)
            retrieved = [{"source": r.source, "section": r.section, "score": r.score} for r in res.results]
            rank = next((i + 1 for i, r in enumerate(retrieved) if r["source"] in case.expected), None)
            above = sum(r["score"] >= min_score for r in retrieved)
            if case.expected:
                passed = rank is not None and rank <= 3 and retrieved[rank - 1]["score"] >= min_score
            else:
                passed = above == 0
            run.results.append(RetrievalCaseResult(
                query=case.query, expected=case.expected, retrieved=retrieved, rank=rank,
                hit_at_1=rank == 1, hit_at_3=rank is not None and rank <= 3, above_threshold=above, passed=passed,
                language=case.language,
            ))
            run.progress = len(run.results)
            if on_progress:
                on_progress(run)

        positives = [r for r in run.results if r.expected]
        negatives = [r for r in run.results if not r.expected]
        n = len(positives) or 1
        run.summary = RetrievalSummary(
            queries=len(run.results),
            hit_at_1=round(sum(r.hit_at_1 for r in positives) / n, 3),
            hit_at_3=round(sum(r.hit_at_3 for r in positives) / n, 3),
            mrr=round(sum(1 / r.rank for r in positives if r.rank) / n, 3),
            negative_rejection=round(sum(r.passed for r in negatives) / len(negatives), 3) if negatives else None,
            pass_rate=round(sum(r.passed for r in run.results) / (len(run.results) or 1), 3),
            chunks=report.chunks,
            index_ms=round(index_ms, 1),
            avg_search_ms=round(sum(search_ms) / (len(search_ms) or 1), 1),
            by_language=_retrieval_by_language(run.results),
        )
        run.status = "done"
    except Exception as exc:  # noqa: BLE001
        log.exception("Retrieval evaluation failed")
        run.status, run.error = "failed", f"{type(exc).__name__}: {exc}"
    finally:
        run.finished_at = _now()
    return run
