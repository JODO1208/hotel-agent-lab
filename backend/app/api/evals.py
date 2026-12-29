"""Evaluation endpoints (lab only). Runs execute in the background; the UI polls their progress.

Only one evaluation runs at a time – they all share the local model, and parallel
runs would distort latency measurements.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path as FilePath
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field

from app.evals.models import AgentEvalConfig, AgentEvalRun, RetrievalConfig, RetrievalEvalRun
from app.evals.runner import load_agent_cases, load_retrieval_cases, new_run_id, run_agent_eval, run_retrieval_eval
from app.evals.store import EvalStore

log = logging.getLogger("hotel_agent_lab.evals")
lab_router = APIRouter(prefix="/evals", tags=["lab"])
RunId = Annotated[str, Path(pattern=r"^[0-9]{8}-[0-9]{6}-[a-f0-9]{4}$")]
TRAINING_REPORT = FilePath(__file__).parent.parent / "training" / "report.json"
_MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")


class Started(BaseModel):
    id: str


def _store(request: Request) -> EvalStore:
    return request.app.state.evals


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _start(request: Request, run, coro_factory) -> Started:
    state = request.app.state
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="An evaluation is already running. Please wait for it to finish.")
    store = _store(request)
    store.live[run.id] = run

    async def job():
        try:
            await coro_factory()
        finally:
            store.save(run)
            store.live.pop(run.id, None)

    state.eval_task = asyncio.create_task(job())
    return Started(id=run.id)


async def _installed_chat_models(base_url: str) -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{base_url}/api/tags")
            resp.raise_for_status()
            names = [m["name"] for m in resp.json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return []
    return sorted(n for n in names if "embed" not in n.lower())


@lab_router.get("/cases")
def cases():
    ref, agent_cases = load_agent_cases()
    return {"reference_date": ref, "agent": agent_cases, "retrieval": load_retrieval_cases()}


@lab_router.get("/models")
async def models(request: Request):
    """Locally installed chat models that can be compared."""
    settings = request.app.state.settings
    return {"default": settings.llm_model, "installed": await _installed_chat_models(settings.ollama_base_url)}


@lab_router.get("/runs")
def runs(request: Request):
    return _store(request).list()


@lab_router.get("/runs/{run_id}")
def run(request: Request, run_id: RunId):
    found = _store(request).get(run_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown run")
    return found


@lab_router.delete("/runs/{run_id}", status_code=204)
def delete_run(request: Request, run_id: RunId):
    if run_id in _store(request).live:
        raise HTTPException(status_code=409, detail="Run is still in progress")
    if not _store(request).delete(run_id):
        raise HTTPException(status_code=404, detail="Unknown run")


@lab_router.post("/runs/agent", status_code=202, response_model=Started)
async def start_agent_eval(request: Request, config: AgentEvalConfig):
    settings = request.app.state.settings
    if config.llm_model:
        installed = await _installed_chat_models(settings.ollama_base_url)
        if not _MODEL_NAME.match(config.llm_model) or (installed and config.llm_model not in installed):
            raise HTTPException(status_code=422, detail="Model is not installed locally (see /api/evals/models)")
    run = AgentEvalRun(id=new_run_id(), config=config, model=config.llm_model or settings.llm_model,
                       started_at=_now())
    knowledge = request.app.state.knowledge if request.app.state.knowledge.ready else None
    chat_model = getattr(request.app.state, "eval_chat_model", None)  # tests inject a fake
    return _start(request, run, lambda: run_agent_eval(run, settings, knowledge, chat_model))


@lab_router.post("/runs/retrieval", status_code=202, response_model=Started)
async def start_retrieval_eval(request: Request, config: RetrievalConfig):
    settings = request.app.state.settings
    run = RetrievalEvalRun(id=new_run_id(), config=config, embedding_model=settings.embedding_model,
                           min_score=settings.rag_min_score, started_at=_now())
    embeddings = request.app.state.knowledge.embeddings
    return _start(request, run, lambda: asyncio.to_thread(run_retrieval_eval, run, settings, embeddings))


# --- LLM as a judge (Version 8.4) -------------------------------------------------------------------------

from app.evals.judge import JudgeStore, judge_model, judge_runs, overview, runs_to_judge  # noqa: E402

JudgeKey = Annotated[str, Path(pattern=r"^[0-9]{8}-[0-9]{6}-[a-f0-9]{4}__[a-z0-9-]{1,60}$")]


class JudgeStart(BaseModel):
    run_ids: list[Annotated[str, Field(pattern=r"^[0-9]{8}-[0-9]{6}-[a-f0-9]{4}$")]] = Field(default_factory=list, max_length=10)
    latest: list[Literal["core", "benchmark", "feedback", "redteam"]] = Field(default_factory=list, max_length=4)


class HumanRating(BaseModel):
    overall: int = Field(ge=1, le=5)
    note: str | None = Field(default=None, max_length=300)


def _judges(request: Request) -> JudgeStore:
    return JudgeStore(request.app.state.settings.eval_dir)


@lab_router.get("/judge")
def judge_overview(request: Request):
    state = request.app.state
    data = overview(_judges(request))
    data["progress"] = getattr(state, "judge_progress", None)
    return data


@lab_router.post("/judge/run", status_code=202)
async def start_judge(request: Request, body: JudgeStart):
    state = request.app.state
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="An evaluation is already running. Please wait for it to finish.")
    runs = runs_to_judge(_store(request), body.run_ids, body.latest)
    if not runs:
        raise HTTPException(status_code=404, detail="No finished agent evaluation run to judge")
    settings = state.settings
    model = getattr(state, "eval_chat_model", None) or judge_model(settings)  # tests inject a fake
    state.judge_progress = {"done": 0, "total": None, "runs": [r["id"] for r in runs], "running": True}

    def progress(n, total, _item):
        state.judge_progress.update(done=n, total=total)

    async def job():
        try:
            await judge_runs(model, runs, _judges(request), settings.llm_model, progress)
        except Exception:  # noqa: BLE001
            log.exception("judge run failed")
        finally:
            state.judge_progress["running"] = False

    state.eval_task = asyncio.create_task(job())
    return {"runs": [r["id"] for r in runs]}


@lab_router.put("/judge/{key}/human")
def rate_answer(request: Request, key: JudgeKey, body: HumanRating):
    try:
        return _judges(request).rate(key, body.overall, body.note)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown answer") from None


# --- Own intent router (Version 8.5) ------------------------------------------------------------------------

@lab_router.get("/router")
def router_report(request: Request):
    """The newest router measurement (python -m app.evals.cli router --train) and the active setting."""
    settings = request.app.state.settings
    folder = settings.eval_dir / "router"
    reports = sorted(folder.glob("*.json"), reverse=True) if folder.exists() else []
    latest = None
    for path in reports:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "llm" in data:  # only full comparisons
            latest = data
            break
    return {"mode": settings.intent_router, "threshold": settings.router_threshold,
            "trained": settings.router_model_path.exists(), "report": latest}


# --- Learning loop of the router (Version 8.6) --------------------------------------------------------------

class LearnReview(BaseModel):
    action: Literal["accept", "reject", "reset"]
    intent: str | None = Field(default=None, max_length=40)


def _learning_conn(request: Request):
    from app.db.connection import connect

    return connect(request.app.state.settings.database_path)


@lab_router.get("/router/learning")
def router_learning_overview(request: Request):
    """Queue (teacher labels to review, team labels), gate history and the live version."""
    from app.agent import router_learning

    conn = _learning_conn(request)
    try:
        return router_learning.overview(request.app.state.settings, conn)
    finally:
        conn.close()


@lab_router.put("/router/learning/{candidate_id}")
def router_learning_review(candidate_id: Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")], body: LearnReview,
                           request: Request):
    from app.agent.router_learning import LearningStore

    try:
        return LearningStore(request.app.state.settings.router_model_path.parent).review(
            candidate_id, body.action, body.intent)
    except LookupError:
        raise HTTPException(status_code=404, detail="Unknown example") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@lab_router.post("/router/learning/run")
async def router_learning_run(request: Request):
    """Retrain now (also with fewer new examples than the automatic minimum), gate, promote or reject."""
    from app import services
    from app.agent import router_learning

    state, settings = request.app.state, request.app.state.settings
    if settings.intent_router == "llm":
        raise HTTPException(status_code=409, detail="The own router is switched off (INTENT_ROUTER=llm).")
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="An evaluation is running – try again when it is done.")

    def run() -> dict:
        conn = _learning_conn(request)
        try:
            return router_learning.learn(settings, services.get_embeddings(settings), conn, force=True)
        finally:
            conn.close()

    try:
        return await asyncio.to_thread(run)
    except Exception as exc:  # noqa: BLE001 – embedding model down etc.
        log.warning("Router learning failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Training failed ({type(exc).__name__}) – see the backend log.") from None


@lab_router.post("/router/learning/rollback")
def router_learning_rollback(request: Request):
    from app.agent import router_learning

    try:
        return router_learning.rollback(request.app.state.settings)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


# --- The tone detector learns, too (Version 13) --------------------------------------------------------------------

def _tone_overview(request: Request) -> dict:
    from app.agent import tone_learning

    conn = _learning_conn(request)
    try:
        return tone_learning.overview(request.app.state.settings, conn, getattr(request.app.state, "tone", None))
    finally:
        conn.close()


@lab_router.get("/tone/learning")
def tone_learning_overview(request: Request):
    return _tone_overview(request)


@lab_router.post("/tone/learning/run")
async def tone_learning_run(request: Request):
    from app.agent import tone_learning

    state = request.app.state
    if getattr(state, "tone", None) is None:
        raise HTTPException(status_code=409, detail="Die Stimmungserkennung läuft gerade nicht.")
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="Gerade läuft eine Messung. Bitte danach noch einmal versuchen.")

    def run() -> dict:
        conn = _learning_conn(request)
        try:
            return tone_learning.learn(state.settings, state.tone.embeddings, conn, state.tone, force=True)
        finally:
            conn.close()

    try:
        result = await asyncio.to_thread(run)
    except Exception as exc:  # noqa: BLE001 – embedding model down etc.
        log.warning("Tone learning failed: %s", exc)
        raise HTTPException(status_code=503, detail="Das Training hat nicht geklappt. Läuft Ollama?") from None
    return {**_tone_overview(request), "result": result}


@lab_router.post("/tone/learning/reset")
def tone_learning_reset(request: Request):
    from app.agent import tone_learning

    if getattr(request.app.state, "tone", None) is None:
        raise HTTPException(status_code=409, detail="Die Stimmungserkennung läuft gerade nicht.")
    tone_learning.reset(request.app.state.settings, request.app.state.tone)
    return _tone_overview(request)


# --- Thumbs down → test case (Version 11) -------------------------------------------------------------------------

from app.agent.intents import TOOLSETS  # noqa: E402
from app.api.hotel import Db  # noqa: E402
from app.api.chat import build_context  # noqa: E402
from app.agent import learned  # noqa: E402
from app.evals import gaps, improve, thumbs, workshop  # noqa: E402
from app.llm.providers import get_chat_model  # noqa: E402

TraceId = Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]
Words = Annotated[list[Annotated[str, Field(max_length=120)]], Field(max_length=6)]


class ThumbCase(BaseModel):
    intent: str | None = Field(default=None, max_length=30)
    must_contain: Words = []
    must_not_contain: Words = []
    note: str | None = Field(default=None, max_length=300)


@lab_router.get("/thumbs")
def thumb_drafts(request: Request, conn: Db):
    return thumbs.drafts(conn, request.app.state.settings.eval_dir, request.app.state.traces.get)


@lab_router.put("/thumbs/{trace_id}")
def add_thumb_case(request: Request, conn: Db, trace_id: TraceId, body: ThumbCase):
    if body.intent and body.intent not in TOOLSETS:
        raise HTTPException(status_code=422, detail="Unknown topic")
    try:
        return thumbs.add_case(conn, request.app.state.settings.eval_dir, trace_id, body.intent, body.must_contain,
                               body.must_not_contain, body.note)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.delete("/thumbs/{trace_id}", status_code=204)
def remove_thumb_case(request: Request, trace_id: TraceId):
    if not thumbs.remove_case(request.app.state.settings.eval_dir, trace_id):
        raise HTTPException(status_code=404, detail="No test case for this answer")


# --- Knowledge gaps (Version 12) ------------------------------------------------------------------------------------

class GapDraft(BaseModel):
    questions: list[Annotated[str, Field(max_length=300)]] = Field(min_length=1, max_length=8)
    fact: str = Field(max_length=gaps.MAX_FACT)


class GapQuestion(BaseModel):
    question: str = Field(min_length=5, max_length=300)
    query: str = Field(max_length=500)
    answer: str = Field(default="", max_length=4000)


class GapEntry(BaseModel):
    trace_ids: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,64}$")]] = Field(max_length=200)
    questions: list[GapQuestion] = Field(min_length=1, max_length=8)
    title: str = Field(max_length=120)
    text: str = Field(max_length=2000)


class GapDismiss(BaseModel):
    trace_ids: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,64}$")]] = Field(min_length=1, max_length=200)


def _gaps(request: Request) -> gaps.Gaps:
    state = request.app.state
    if getattr(state, "gaps", None) is None:
        state.gaps = gaps.Gaps(state.settings.eval_dir, state.knowledge)
    return state.gaps


@lab_router.get("/gaps")
def knowledge_gaps(request: Request, conn: Db):
    """Questions the front desk could not answer, grouped – and what has been written down since."""
    down = {r[0] for r in conn.execute("SELECT ref FROM guest_ratings WHERE kind = 'answer' AND score = 0")}
    try:
        return _gaps(request).overview(request.app.state.traces, down)
    except Exception as exc:  # noqa: BLE001 – embedding model down
        log.warning("Knowledge gaps not available: %s", exc)
        raise HTTPException(status_code=503, detail="Das Embedding-Modell ist gerade nicht erreichbar.") from None


@lab_router.post("/gaps/draft")
async def draft_entry(request: Request, body: GapDraft):
    try:
        return await _gaps(request).draft(request.app.state.chat_model, body.questions, body.fact)
    except gaps.GapError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.post("/gaps", status_code=201)
def add_entry(request: Request, body: GapEntry):
    state = request.app.state
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="Gerade läuft eine Messung. Neues Wissen würde sie verfälschen.")
    try:
        return _gaps(request).add(body.trace_ids, [q.model_dump() for q in body.questions], body.title, body.text)
    except gaps.GapError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.post("/gaps/dismiss", status_code=204)
def dismiss_gap(request: Request, body: GapDismiss):
    _gaps(request).dismiss(body.trace_ids)


@lab_router.post("/gaps/{entry_id}/try")
async def try_entry(request: Request, entry_id: Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]):
    """Ask the guest's question once more, through the real front desk."""
    store, state = _gaps(request), request.app.state
    entry = store.entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unknown entry")
    session, answer, trace_id = f"gap-{entry_id}-{new_run_id()}", "", None
    context = build_context(state, state.settings, None, "text", entry["question"])
    async for ev in state.runner.stream(entry["question"], session, context):
        trace_id = ev.get("trace_id") or trace_id
        if ev["type"] == "final":
            answer = ev["answer"]
    await state.checkpointer.adelete_thread(session)
    trace = state.traces.get(trace_id) if trace_id else None
    return store.note_answer(entry_id, answer, bool(trace and any(s.source == gaps.DOCUMENT for s in trace.sources)))


@lab_router.delete("/gaps/{entry_id}", status_code=204)
def remove_entry(request: Request, entry_id: Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]):
    if not _gaps(request).remove(entry_id):
        raise HTTPException(status_code=404, detail="Unknown entry")


# --- Self-improvement (Version 12) ---------------------------------------------------------------------------------

ReportId = Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]


@lab_router.get("/improve")
def improvement(request: Request):
    """The last (or running) round and the rules in use."""
    state = request.app.state
    cases = improve.pick_cases(state.settings.eval_dir)
    live = getattr(state, "improve_report", None)
    return {"report": live or improve.load(state.settings.eval_dir), "rules": learned.rules(state.settings.learned_rules_path), "max_rules": learned.MAX_RULES,
            "cases": {k: len(v) for k, v in cases.items()}, "busy": live is None and state.eval_task is not None and not state.eval_task.done()}


@lab_router.post("/improve", status_code=202)
async def start_improvement(request: Request):
    state = request.app.state
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="Gerade läuft schon eine Messung. Bitte warte, bis sie fertig ist.")
    knowledge = state.knowledge if state.knowledge.ready else None
    model = getattr(state, "eval_chat_model", None)
    loop = improve.Loop(state.settings, improve.runner_for(state.settings, knowledge, model), model or get_chat_model(state.settings.model_copy(update={"llm_temperature": 0.7})))  # ideas may vary, answers may not
    state.improve_report = loop.report

    async def job() -> None:
        try:
            await loop.run()
        finally:
            state.improve_report = None  # from now on the stored report counts

    state.eval_task = state.improve_task = asyncio.create_task(job())
    return {"id": loop.report["id"]}


@lab_router.post("/improve/stop", status_code=204)
async def stop_improvement(request: Request):
    task = getattr(request.app.state, "improve_task", None)
    if task is None or task.done():
        raise HTTPException(status_code=409, detail="Gerade läuft keine Runde.")
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@lab_router.post("/improve/{report_id}/adopt")
def adopt_rules(request: Request, report_id: ReportId):
    return _workshop(improve.adopt, request.app.state.settings, report_id)


@lab_router.post("/improve/{report_id}/reject", status_code=204)
def reject_rules(request: Request, report_id: ReportId):
    _workshop(improve.reject, request.app.state.settings, report_id)


@lab_router.delete("/improve/rules/{rule_id}", status_code=204)
def take_back_rule(request: Request, rule_id: ReportId):
    if not improve.take_back(request.app.state.settings, rule_id):
        raise HTTPException(status_code=404, detail="Unknown rule")


# --- Prompt workshop (Version 11) ---------------------------------------------------------------------------------

VersionId = Annotated[str, Field(pattern=r"^[a-z0-9]{1,30}$")]


class PromptVersion(BaseModel):
    name: str = Field(max_length=60)
    target: str = Field(max_length=30)
    text: str = Field(max_length=workshop.MAX_CHARS)


class Comparison(BaseModel):
    a: VersionId
    b: VersionId
    size: Literal["quick", "core", "redteam"] = "quick"


def _workshop(action, *args):
    try:
        return action(*args)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.get("/prompts")
def prompt_versions(request: Request):
    folder = request.app.state.settings.eval_dir
    pairs: dict[str, dict] = {}
    for r in _store(request).list():  # both runs of a comparison carry the same label
        if (r["config"] or {}).get("prompt_version") and r["config"]["label"].startswith("Werkstatt "):
            side = "b" if r["config"]["label"].endswith(" B") else "a"
            pairs.setdefault(r["config"]["label"][:-2], {})[side] = {k: r[k] for k in ("id", "status", "progress", "total", "started_at", "config")}
    return {"targets": workshop.targets(folder), "versions": workshop.load(folder),
            "sizes": {s: len(workshop.pick_cases(s, "system", folder)[1]) for s in ("quick", "core", "redteam")},
            "comparisons": [{"key": k, **p} for k, p in pairs.items() if {"a", "b"} <= set(p)][:12]}


@lab_router.post("/prompts", status_code=201)
def create_prompt(request: Request, body: PromptVersion):
    return _workshop(workshop.save, request.app.state.settings.eval_dir, body.name, body.target, body.text)


@lab_router.put("/prompts/{version_id}")
def change_prompt(request: Request, version_id: Annotated[str, Path(pattern=r"^[a-z0-9]{1,30}$")], body: PromptVersion):
    return _workshop(workshop.save, request.app.state.settings.eval_dir, body.name, body.target, body.text, version_id)


@lab_router.delete("/prompts/{version_id}", status_code=204)
def delete_prompt(request: Request, version_id: Annotated[str, Path(pattern=r"^[a-z0-9]{1,30}$")]):
    if not workshop.delete(request.app.state.settings.eval_dir, version_id):
        raise HTTPException(status_code=404, detail="Unknown or built-in version")


@lab_router.post("/prompts/compare", status_code=202)
async def compare_prompts(request: Request, body: Comparison):
    state, folder = request.app.state, request.app.state.settings.eval_dir
    if body.a == body.b:
        raise HTTPException(status_code=422, detail="Choose two different versions")
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="An evaluation is already running. Please wait for it to finish.")
    versions = [_workshop(workshop.get, folder, v) for v in (body.a, body.b)]
    target = next((v["target"] for v in versions if v["target"] != "system"), "system")
    suite, ids = workshop.pick_cases(body.size, target, folder)
    first = new_run_id()
    runs = [AgentEvalRun(id=i, model=state.settings.llm_model, started_at=_now(), total=len(ids), config=AgentEvalConfig(
        label=f"Werkstatt {first} {side}", suite=suite, case_ids=ids, prompt_version=v["id"]))
        for i, side, v in zip((first, new_run_id()), "AB", versions)]
    store, turns = _store(request), workshop.Turns()
    knowledge = state.knowledge if state.knowledge.ready else None
    chat_model = getattr(state, "eval_chat_model", None)

    async def one(i: int) -> None:
        try:
            await run_agent_eval(runs[i], state.settings, knowledge, chat_model, overrides=workshop.overrides(versions[i]),
                                 slot=lambda: turns.slot(i))
        finally:
            await turns.finish(i)

    async def job() -> None:
        try:
            await asyncio.gather(one(0), one(1))
        finally:
            for r in runs:
                store.save(r)
                store.live.pop(r.id, None)

    for r in runs:
        store.live[r.id] = r
    state.eval_task = asyncio.create_task(job())
    return {"a": runs[0].id, "b": runs[1].id}


@lab_router.get("/prompts/compare/{a}/{b}")
def comparison(request: Request, a: RunId, b: RunId):
    runs = [_store(request).get(i) for i in (a, b)]
    if any(r is None or r.kind != "agent" for r in runs):
        raise HTTPException(status_code=404, detail="Unknown run")
    names = {v["id"]: v["name"] for v in workshop.load(request.app.state.settings.eval_dir)}
    out = workshop.compare(*(r.model_dump(mode="json") for r in runs))
    return {**out, "status": "running" if any(r.status == "running" for r in runs) else "failed" if any(r.status == "failed" for r in runs) else "done",
            "progress": sum(r.progress for r in runs), "steps": sum(r.total for r in runs),
            "names": [names.get(r.config.prompt_version, "gelöschte Fassung") for r in runs], "suite": runs[0].config.suite}


# --- Fine-tuned small model (Version 11): measured in the terminal, shown in the AI Lab ------------------------------

@lab_router.get("/training")
def training_report(request: Request):
    path = TRAINING_REPORT
    if not path.exists():
        raise HTTPException(status_code=404, detail="No fine-tuning has been measured yet")
    from app.llm import small

    allowed, why = small.state(request.app.state.settings)
    own = small.running()
    return {**json.loads(path.read_text(encoding="utf-8")),
            "live": {"working": own is not None and own.ready, "why": why or ("" if own is not None and own.ready else "Es startet gerade." if allowed else ""),
                     "asked": own.asked if own else 0, "delivered": own.delivered if own else 0}}
