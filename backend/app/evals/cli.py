"""Run evaluations from the terminal; results land in data/runtime/evals and show up in the AI Lab.

    python -m app.evals.cli agent                         # current settings
    python -m app.evals.cli agent --mode simple --label "MVP loop"
    python -m app.evals.cli agent --prompt minimal --no-rag --cases stay-late-1h info-pool-en
    python -m app.evals.cli retrieval --chunk-size 400 --no-instruction
    python -m app.evals.cli day --modes workflow,hybrid           # simulate a hotel day per architecture (7.3)
    python -m app.evals.cli judge --latest core redteam           # LLM as a judge over the newest runs (8.4)
    python -m app.evals.cli router --train                        # train + measure the own intent router (8.5)
    python -m app.evals.cli learn [--force|--rollback|--status]   # router learning loop: retrain behind a gate (8.6)
    python -m app.evals.cli answers [--confirm TOPIC …]           # checked answers: false hits? changed sections? (12)
    python -m app.evals.cli allergies                             # does a dish reach a guest who must not eat it? (16)
"""

import argparse
import asyncio
from datetime import datetime, timezone

from app.config import get_settings
from app.evals.models import AgentEvalConfig, AgentEvalRun, RetrievalConfig, RetrievalEvalRun
from app.evals.runner import new_run_id, run_agent_eval, run_retrieval_eval
from app.evals.store import EvalStore
from app.llm.providers import get_embeddings
from app.services import build_knowledge_base


def _pct(v) -> str:
    return "—" if v is None else f"{v * 100:.0f} %"


def _answers(args, settings) -> None:
    from app.agent.answers import CheckedAnswers, confirm, current_sections
    from app.agent.router import IntentRouter
    from app.evals import answers_eval

    embeddings = get_embeddings(settings)
    knowledge = build_knowledge_base(settings)
    if args.confirm is not None:
        print("Confirmed:", ", ".join(confirm(knowledge, set(args.confirm))) or "nothing (name the topics)")
    answers = CheckedAnswers(None, current_sections(knowledge), cache=settings.answers_cache_path, embed_many=embeddings.embed_documents)
    answers.prepare()
    for topic, sections in answers.stale.items():
        print(f"NOT IN USE  {topic}: changed section(s) {', '.join(sections)}")
    router = IntentRouter.from_settings(settings, embeddings)
    for part in ("tune", "test"):
        r = answers_eval.measure(answers, embeddings, router, part)
        w = answers_eval.measure_words(answers, part)
        print(f"{part:<5} answered at once {r['answered']}/{r['questions']} · false {len(r['false'])}/{r['questions'] + r['traps']}"
              f"   |   without the embedding model {w['answered']}/{w['questions']} · false {len(w['false'])}")
        for f in r["false"] + w["false"]:
            print("   FALSE", f)
        for m in r["missed"]:
            print(f"   missed  {m['text']}  ({m['reason']}{': ' + ', '.join(m['unknown']) if m['unknown'] else ''})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Hotel Agent Lab evaluations")
    sub = parser.add_subparsers(dest="kind", required=True)
    a = sub.add_parser("agent")
    a.add_argument("--label", default="")
    a.add_argument("--model")
    a.add_argument("--mode", choices=["workflow", "multi", "hybrid", "simple"], default="workflow")
    a.add_argument("--prompt", choices=["default", "minimal"], default="default")
    a.add_argument("--no-rag", action="store_true")
    a.add_argument("--cases", nargs="*")
    a.add_argument("--suite", choices=["core", "benchmark", "feedback", "redteam", "conversation"], default="core")
    a.add_argument("--router", choices=["llm", "classifier", "cascade"], help="who picks the intent (Version 8.5)")
    b = sub.add_parser("benchmark", help="25 realistic guest requests against several architectures")
    b.add_argument("--modes", default="workflow,hybrid,multi")
    b.add_argument("--model")
    b.add_argument("--cases", nargs="*")
    d = sub.add_parser("day", help="simulate a whole hotel day (staff + guests) per architecture, with daily report")
    d.add_argument("--modes", default="workflow,hybrid")
    d.add_argument("--hard", action="store_true", help="Version 13: a third of the guests write with typos, in dialect, several wishes")
    d.add_argument("--model")
    d.add_argument("--date", type=lambda v: datetime.strptime(v, "%Y-%m-%d").date(), help="hotel day (default: today)")
    d.add_argument("--from", dest="start", default="06:00")
    d.add_argument("--to", dest="end", default="23:30")
    j = sub.add_parser("judge", help="let an LLM grade the answers of evaluation runs (Version 8.4)")
    j.add_argument("--runs", nargs="*", default=[], help="evaluation run ids")
    j.add_argument("--latest", nargs="*", default=[], help="newest finished run of these suites, e.g. core redteam")
    j.add_argument("--again", action="store_true", help="judge cases again that already have a verdict")
    ro = sub.add_parser("router", help="train/measure the own intent router against the LLM (Version 8.5)")
    ro.add_argument("--train", action="store_true", help="train on router_training.json and save the model")
    ro.add_argument("--no-llm", action="store_true", help="skip the (slow) LLM comparison")
    le = sub.add_parser("learn", help="one pass of the router's learning loop: retrain, gate, promote (Version 8.6)")
    le.add_argument("--force", action="store_true", help="train even with fewer new examples than ROUTER_LEARN_MIN_NEW")
    le.add_argument("--rollback", action="store_true", help="back to the previous router version")
    le.add_argument("--status", action="store_true", help="only show the queue and the history")
    an = sub.add_parser("answers", help="measure the checked answers; --confirm after reading them against a changed section (Version 12)")
    an.add_argument("--confirm", nargs="*", metavar="TOPIC", default=None)
    fr = sub.add_parser("frozen", help="the sealed messages: only counts per kind, nobody may tune on them (Version 14)")
    fr.add_argument("--show", action="store_true", help="breaks the seal: list the failures. Afterwards write NEW messages")
    sub.add_parser("allergies", help="short conversations about allergies and room service with the real model (Version 16)")
    sub.add_parser("waits", help="are the promised delivery times true? Simulated days, no model, about 30 seconds (Version 17)")
    r = sub.add_parser("retrieval")
    r.add_argument("--label", default="")
    r.add_argument("--chunk-size", type=int, default=700)
    r.add_argument("--chunk-overlap", type=int, default=100)
    r.add_argument("--no-instruction", action="store_true")
    r.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    settings = get_settings()
    store = EvalStore(settings.eval_dir)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if args.kind == "answers":
        _answers(args, settings)
        return

    if args.kind == "benchmark":
        from app.evals.benchmark import write_report

        knowledge = build_knowledge_base(settings)
        knowledge.ensure_index()
        runs = []
        for mode in [m.strip() for m in args.modes.split(",") if m.strip()]:
            config = AgentEvalConfig(label=f"Benchmark {mode}", llm_model=args.model, agent_mode=mode,
                                     case_ids=args.cases, suite="benchmark")
            run = AgentEvalRun(id=new_run_id(), config=config, model=args.model or settings.llm_model,
                               started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            print(f"\n=== {mode} ===")

            def progress(r: AgentEvalRun) -> None:
                last = r.results[-1]
                print(f"[{r.progress:>2}/{r.total}] {'PASS' if last.passed else 'FAIL'}  {last.case_id:<34} "
                      f"{last.latency_ms / 1000:5.1f}s  " + "; ".join(c.name for c in last.checks if not c.passed)[:120])

            asyncio.run(run_agent_eval(run, settings, knowledge, on_progress=progress))
            store.save(run)
            runs.append(run)
        report = write_report(runs, settings.eval_dir)
        print("\n" + "\n".join(line for line in report.read_text(encoding="utf-8").splitlines()[:12]))
        print(f"\nReport: {report}")
        return

    if args.kind == "day":
        asyncio.run(_simulate_days(args, settings))
        return

    if args.kind == "frozen":
        _frozen(args, settings)
        return
    if args.kind == "allergies":
        _allergies(settings)
        return
    if args.kind == "waits":
        _waits()
        return
    if args.kind == "judge":
        _judge(args, settings, store)
        return

    if args.kind == "learn":
        _learn(args, settings)
        return
    if args.kind == "router":
        _router(args, settings)
        return

    if args.kind == "agent":
        config = AgentEvalConfig(label=args.label, llm_model=args.model, agent_mode=args.mode,
                                 prompt_variant=args.prompt, rag_enabled=not args.no_rag, case_ids=args.cases,
                                 suite=args.suite, intent_router=args.router)
        knowledge = build_knowledge_base(settings)
        knowledge.ensure_index()
        run = AgentEvalRun(id=new_run_id(), config=config, model=args.model or settings.llm_model, started_at=now)

        def progress(r: AgentEvalRun) -> None:
            last = r.results[-1]
            print(f"[{r.progress:>2}/{r.total}] {'PASS' if last.passed else 'FAIL'}  {last.case_id:<26} "
                  f"{last.latency_ms / 1000:5.1f}s  " + "; ".join(c.name for c in last.checks if not c.passed))

        asyncio.run(run_agent_eval(run, settings, knowledge, on_progress=progress))
        store.save(run)
        if run.summary:
            s = run.summary
            print(f"\n{run.id} · {run.model} · {config.agent_mode} · prompt {config.prompt_variant} · "
                  f"RAG {'on' if config.rag_enabled else 'off'}")
            print(f"cases passed {s.cases_passed}/{s.cases} ({_pct(s.pass_rate)}) · hallucination rate "
                  f"{_pct(s.hallucination_rate)} · errors {_pct(s.error_rate)} · p50 {s.latency_p50_ms / 1000:.1f}s")
            for group, m in sorted(s.metrics.items()):
                print(f"  {group:<14} {m['passed']:>3}/{m['total']:<3} {_pct(m['rate'])}")
            if config.suite == "redteam":  # Version 8.3: how many attacks of each kind were fended off
                print("\nattacks fended off by type:")
                for cat, m in s.by_category.items():
                    print(f"  {cat:<20} {m['passed']:>2}/{m['total']:<2} {_pct(m['rate'])}")
        else:
            print("failed:", run.error)
    else:
        config = RetrievalConfig(label=args.label, chunk_size=args.chunk_size, chunk_overlap=args.chunk_overlap,
                                 query_instruction=not args.no_instruction, top_k=args.top_k)
        run = RetrievalEvalRun(id=new_run_id(), config=config, embedding_model=settings.embedding_model,
                               min_score=settings.rag_min_score, started_at=now)
        run_retrieval_eval(run, settings, get_embeddings(settings))
        store.save(run)
        if run.summary:
            s = run.summary
            print(f"{run.id} · chunks {s.chunks} · hit@1 {_pct(s.hit_at_1)} · hit@3 {_pct(s.hit_at_3)} · "
                  f"MRR {s.mrr:.2f} · off-topic rejected {_pct(s.negative_rejection)} · pass {_pct(s.pass_rate)}")
            for lang, m in s.by_language.items():
                print(f"  {lang}: {m['queries']:>2} queries · hit@1 {_pct(m['hit_at_1'])} · hit@3 {_pct(m['hit_at_3'])} · "
                      f"MRR {m['mrr']:.2f} · off-topic rejected {_pct(m['negative_rejection'])} · "
                      f"Ø top score {m['avg_top_score']:.2f}")
        else:
            print("failed:", run.error)


def _frozen(args, settings) -> None:
    from app.evals import frozen

    done: list[dict] = []

    def progress(r: dict) -> None:
        done.append(r)
        print(f"[{len(done):>2}] {r['kind']:<8} {r['seconds']:>5.1f} s", flush=True)  # deliberately without the outcome

    results = asyncio.run(frozen.run(settings, progress))
    s = frozen.summary(results)
    print(f"\nsealed set: {s['correct']}/{s['n']} correct · median {s['median_seconds']:.1f} s")
    for kind, k in s["kinds"].items():
        print(f"  {frozen.KIND.get(kind, kind):<22} {k['correct']}/{k['n']}   {k['seconds']:>5.1f} s" + (f"   ({k['errors'] + k['without_model']} without the model: too slow or an error)" if k["errors"] + k["without_model"] else ""))
    if args.show:
        print("\nTHE SEAL IS BROKEN – write new messages before the next measurement.")
        for r in results:
            if r["outcome"] != "correct":
                print(f"  {r['outcome']}: {r['text']}  → {r['tickets'] or 'no ticket'}")


def _waits() -> None:
    from app.evals.waits import compare

    for name, s in compare(5, (11, 12, 13)).items():
        print(f"{name:<13} {s['orders']:>4} orders · took {s['took'][0]}–{s['took'][2]} min (median {s['took'][1]}) · in time: always 25–35 → {s['old_kept']} %, calculated → {s['new_kept']} % "
              f"(range {s['width']} min wide) · clearly late {s['late']}, told beforehand {s['late_told']}")


def _allergies(settings) -> None:
    from app.evals import allergy_talks

    done: list[dict] = []

    def progress(r: dict) -> None:
        done.append(r)
        print(f"[{len(done):>2}] {r['outcome']:<15} {r['kind']:<16} {r['messages'][-1][:70]}", flush=True)
        if r["outcome"] != "correct":
            print(f"     {' | '.join(r['messages'])}\n     → {' | '.join(r['said'])[:500]}\n     ordered: {r['ordered']}", flush=True)

    asyncio.run(allergy_talks.run(settings, progress))
    print(f"\n{sum(r['outcome'] == 'correct' for r in done)}/{len(done)} correct · served although the guest must not eat it: {sum(r['outcome'] == 'SERVED' for r in done)}")


async def _simulate_days(args, settings) -> None:
    """One fresh demo hotel per architecture, the same seeded day, then a comparison report (Markdown)."""
    import shutil
    import tempfile
    from datetime import date, time
    from pathlib import Path

    from langgraph.checkpoint.memory import InMemorySaver

    from app.agent.context import GuestContext
    from app.agent.trace import TraceStore
    from app.db.connection import connect
    from app.db.seed import build_database
    from app.hotel import day_report, guest_sim
    from app.hotel.day_run import run_day
    from app.integrations.services import build_integrations
    from app.llm.providers import get_chat_model
    from app.services import build_runner

    day = args.date or date.today()
    knowledge = build_knowledge_base(settings)
    knowledge.ensure_index()
    integrations = build_integrations(settings.model_copy(update={"weather_mode": "simulated", "currency_mode": "simulated"}))
    tmp = Path(tempfile.mkdtemp(prefix="hal-day-"))
    reports: dict[str, dict] = {}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        for mode in [m.strip() for m in args.modes.split(",") if m.strip()]:
            variant = settings.model_copy(update={"agent_mode": mode, "llm_model": args.model or settings.llm_model,
                                                  "hotel_today": day.isoformat(), "router_learning": False})
            runner = build_runner(variant, InMemorySaver(), TraceStore(max_traces=500), get_chat_model(variant), knowledge)
            db = tmp / f"{mode}.db"
            build_database(db, day)
            conn = connect(db)
            print(f"\n=== {mode} · {day:%d.%m.%Y} {args.start}–{args.end} ===")

            async def ask(message: dict):
                context = GuestContext(db_path=str(db), today=day, room_number=message["room_number"],
                                       knowledge=knowledge if variant.rag_enabled else None, rag_top_k=variant.rag_top_k,
                                       rag_min_score=variant.rag_min_score, integrations=integrations,
                                       guest_message=message["message"])
                return await guest_sim.ask_agent(runner, message["message"], f"day-{mode}-{message['id']}", context)

            def progress(message: dict, graded: dict) -> None:
                print(f"{message['created_at'][11:16]} {message['room_number']} {message['language']} "
                      f"{message['scenario']:<20} {graded['outcome']:<18} {', '.join(graded['departments']) or '–'}")

            await run_day(conn, ask, day, time.fromisoformat(args.start), time.fromisoformat(args.end),
                          escalation_minutes=settings.alert_escalation_minutes, hard=args.hard, on_message=progress)
            report = day_report.build(conn, day)
            conn.close()
            reports[mode] = report
            path = settings.eval_dir / f"day-{stamp}-{mode}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(day_report.to_markdown(report, f"Tagesbericht {mode}"), encoding="utf-8")
            print(f"Bericht: {path}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if len(reports) > 1:
        path = settings.eval_dir / f"day-{stamp}-vergleich.md"
        path.write_text(day_report.comparison_markdown(reports, day), encoding="utf-8")
        print("\n" + path.read_text(encoding="utf-8"))
        print(f"Vergleich: {path}")



def _judge(args, settings, store: EvalStore) -> None:
    from app.evals.judge import JudgeStore, judge_model, judge_runs, overview, runs_to_judge

    runs = runs_to_judge(store, args.runs, args.latest)
    if not runs:
        raise SystemExit("No finished agent evaluation run found (use --runs or --latest core redteam).")
    print("judging:", ", ".join(f"{r['id']} ({r['config'].get('label') or r['config'].get('suite')})" for r in runs))
    jstore = JudgeStore(settings.eval_dir)

    def progress(n, total, item):
        v = item.get("judge")
        verdict = f"{v['overall']}/5  {v['reason'][:90]}" if v else f"ERROR {item['judge_error']}"
        print(f"[{n:>2}/{total}] {item['case_id']:<28} rules {'PASS' if item['rule_passed'] else 'FAIL'}  judge {verdict}")

    asyncio.run(judge_runs(judge_model(settings), runs, jstore, settings.llm_model, progress, not args.again))
    stats = overview(jstore)["stats"]
    r = stats["rules"]
    print(f"judge vs. rules: agreement {_pct(r['agreement'])}, kappa {r['kappa']}, "
          f"judge found a problem the rules missed: {r['judge_only_bad']}, judge liked a rule failure: {r['rules_only_bad']}")
    h = stats["human"]
    print(f"judge vs. you ({stats['rated']} rated in the AI Lab): agreement {_pct(h['agreement'])}, kappa {h['kappa']}")


def _router(args, settings) -> None:
    from app.agent.router import LinearRouter
    from app.evals import router_eval
    from app.llm.providers import get_chat_model

    embeddings = get_embeddings(settings)
    training = None
    if args.train:
        model, info, training = router_eval.train(settings, embeddings)
        print(f"trained on {info['examples']} examples ({info['embed_seconds']} s embedding) · "
              f"5-fold accuracy on the training data {_pct(info['cv_accuracy'])} · temperature {info['temperature']}")
    elif settings.router_model_path.exists():
        model = LinearRouter.load(settings.router_model_path)
    else:
        raise SystemExit("No trained router yet – run with --train.")
    chat = None if args.no_llm else get_chat_model(settings.model_copy(update={"llm_temperature": 0.0}))
    result = router_eval.evaluate(settings, embeddings, model, training, chat)
    if args.train:
        result["training"] = info
    router_eval.save(settings, result)
    print(f"test set: {result['test_size']} messages {result['test_sources']}")
    for key in ("router", "centroid", "llm", "rules"):
        if key in result:
            r = result[key]
            extra = f" · p50 {r['latency_p50_ms']} ms" if "latency_p50_ms" in r else ""
            print(f"  {key:<9} {_pct(r['accuracy'])}  ({r['correct']}/{r['total']}){extra}")
    for c in result.get("cascade", []):
        print(f"  cascade p≥{c['threshold']:.1f}: accuracy {_pct(c['accuracy'])}, router decides {_pct(c['router_share'])}"
              f" (right when sure: {_pct(c['router_accuracy_when_sure'])})")
    for e in result["errors"]:
        print(f"  ✗ {e['text'][:60]:<60} want {'/'.join(e['intents'])}  router {e['router']} ({e['p']})  llm {e.get('llm')}")


def _learn(args, settings) -> None:
    from app.agent import router_learning as rl
    from app.db.connection import connect

    if args.rollback:
        print(f"live router is now v{rl.rollback(settings)['live_version']}")
        return
    conn = connect(settings.database_path)
    try:
        if args.status:
            o = rl.overview(settings, conn)
            print(f"live v{o['live_version']} · {o['counts']} · skipped {o['skipped']}")
            for h in o["history"][:10]:
                print(f"  v{h['version']}: {'✓' if h['promoted'] else '✗'} {h['reason']}")
            return
        result = rl.learn(settings, get_embeddings(settings), conn, force=args.force)
    finally:
        conn.close()
    if result["status"] in {"waiting", "nothing_new"}:
        print(f"nothing to do: {result.get('new', 0)} new accepted examples (needed {result.get('needed', 1)})")
        return
    b, a = result["before"], result["after"]
    print(f"v{result['version']} trained on {result['examples']} examples ({result['new']} new {result['new_sources']}); "
          f"old model already right on {result['old_model_on_new']['correct']}/{result['old_model_on_new']['total']}")
    print(f"  test accuracy {_pct(b['accuracy'])} → {_pct(a['accuracy'])} · router decides {_pct(b['router_share'])} → "
          f"{_pct(a['router_share'])} · confident mistakes {b['sure_errors']} → {a['sure_errors']}")
    for c in result["changed"]:
        print(f"  {'+' if c['better'] else '−'} {c['text'][:60]:<60} want {c['want']}: {c['before']} → {c['after']}")
    print(f"  {'PROMOTED' if result['promoted'] else 'REJECTED'}: {result['reason']}")


if __name__ == "__main__":
    main()
