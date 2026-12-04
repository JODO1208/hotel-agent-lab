"""Benchmark (Version 6.4): the 25 realistic guest requests against several agent architectures.

    python -m app.evals.cli benchmark                                  # workflow, hybrid, multi
    python -m app.evals.cli benchmark --modes hybrid --cases bench-01-rs-allergy bench-10-stress

Each architecture runs the suite as a normal evaluation run (visible in AI Lab → Evaluation). This module adds
the comparison: a Markdown report with a summary per architecture, a case-by-case matrix, the consistency of
the repeated requests (11/14, 12/15, 13/16) and every answer for manual review.
"""

from datetime import datetime
from pathlib import Path

from app.evals.models import AgentEvalRun

REPEATS = [("bench-11-rs-lactose", "bench-14-rs-lactose-repeat"),
           ("bench-12-shower-towels", "bench-15-shower-towels-repeat"),
           ("bench-13-spa-dinner-late", "bench-16-spa-dinner-late-repeat")]


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f} %"


def _fingerprint(result) -> tuple:
    """What a guest would notice: which tools ran, which departments got tickets, which dialog appeared."""
    tickets = tuple(sorted(t.split(":")[0] for t in result.tickets))
    conf = (result.confirmation or {}).get("kind") if isinstance(result.confirmation, dict) else None
    return tuple(sorted(set(result.tools))), tickets, conf


def write_report(runs: list[AgentEvalRun], out_dir: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    lines = [f"# Benchmark – {len(runs[0].results) if runs else 0} Anfragen", "",
             f"Erstellt {datetime.now():%Y-%m-%d %H:%M} · Modell `{runs[0].model if runs else '-'}`", ""]

    lines += ["## Überblick", "", "| Architektur | bestanden | Ehrlichkeit (Halluzination) | Aktionen | Sprache | p50 | Ø Tokens |",
              "|---|---|---|---|---|---|---|"]
    for run in runs:
        s = run.summary
        if s is None:
            lines.append(f"| {run.config.agent_mode} | Fehler: {run.error} | | | | | |")
            continue
        m = s.metrics
        cell = lambda name: f"{m[name]['passed']}/{m[name]['total']}" if name in m else "–"  # noqa: E731
        lines.append(f"| {run.config.agent_mode} | **{s.cases_passed}/{s.cases}** | {cell('hallucination')} | {cell('action')} | "
                     f"{cell('language')} | {s.latency_p50_ms / 1000:.1f} s | {s.avg_tokens:.0f} |")

    lines += ["", "## Fall für Fall", "", "| Fall | " + " | ".join(r.config.agent_mode for r in runs) + " |",
              "|---" * (len(runs) + 1) + "|"]
    by_mode = [{c.case_id: c for c in r.results} for r in runs]
    for case_id in [c.case_id for c in runs[0].results] if runs else []:
        cells = []
        for results in by_mode:
            c = results.get(case_id)
            if c is None:
                cells.append("–")
                continue
            failed = [k.name for k in c.checks if not k.passed]
            cells.append("✅" if c.passed else "❌ " + "; ".join(failed)[:90])
        lines.append(f"| {case_id} | " + " | ".join(cells) + " |")

    lines += ["", "## Konsistenz bei identischen Anfragen", "",
              "Gleiche Anfrage, zweimal gestellt – gleiche Tools, gleiche Tickets, gleicher Dialog?", "",
              "| Paar | " + " | ".join(r.config.agent_mode for r in runs) + " |", "|---" * (len(runs) + 1) + "|"]
    for a, b in REPEATS:
        cells = []
        for results in by_mode:
            if a in results and b in results:
                same = _fingerprint(results[a]) == _fingerprint(results[b])
                cells.append("gleich" if same else "**unterschiedlich**")
            else:
                cells.append("–")
        lines.append(f"| {a.split('-', 2)[1]} ↔ {b.split('-', 2)[1]} | " + " | ".join(cells) + " |")

    lines += ["", "## Antworten zur manuellen Prüfung", ""]
    for case_id in [c.case_id for c in runs[0].results] if runs else []:
        first = by_mode[0][case_id]
        lines += [f"### {case_id}", "", f"> {first.message}", ""]
        for run, results in zip(runs, by_mode):
            c = results.get(case_id)
            if c is None:
                continue
            conf = c.confirmation.get("kind") if isinstance(c.confirmation, dict) else None
            lines += [f"**{run.config.agent_mode}** · {'bestanden' if c.passed else 'nicht bestanden'} · "
                      f"{c.latency_ms / 1000:.1f} s · Tools: {', '.join(c.tools) or '—'}"
                      + (f" · Tickets: {', '.join(c.tickets)}" if c.tickets else "")
                      + (f" · Dialog: {conf}" if conf else ""), "",
                      (c.answer or "(keine Antwort)").strip().replace("\n", " ")[:900], ""]
    path = out_dir / f"benchmark-{stamp}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
