"""Operations analytics for the AI Lab (Version 7.5): staff, model speed, routing quality, improvement potential.

Learning notes
- Like the daily report, everything comes from data the hotel stores anyway – request log, alerts, graded
  guest messages. The difference: a period of several days, and comparisons BETWEEN people and scenarios.
- Fair comparisons need a reference. A departure cleaning takes longer than bringing towels, so a person's speed
  is measured against the median of their own department ("speed index": department median / own median –
  above 1 = faster than usual).
- Small numbers lie: rankings only include people with at least MIN_TASKS completed tasks, and every value comes
  with its n. With simulated staff, differences mostly reflect shift times and workload (their work times are
  seeded random draws around the same typical duration) – the view says so.
- The confusion matrix (expected department × department the AI chose) shows not only HOW OFTEN the routing is
  wrong but WHICH WAY – the starting point for a house rule.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from app.hotel import clock, downtime, emergency
from app.hotel.day_report import DEPARTMENTS, _stats

MIN_TASKS = 3
LATENCY_BINS = [(0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 60), (60, None)]
TARGETS = ["housekeeping", "maintenance", "front_desk", "none"]


def build(conn: sqlite3.Connection, days: int = 14) -> dict:
    today = clock.now(conn).date()
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time()).isoformat()
    staff = _staff(conn, since)
    model = _model(conn, since)
    routing = _routing(conn, since)
    report = {"period": {"days": days, "from": (today - timedelta(days=days - 1)).isoformat(), "to": today.isoformat()},
              "staff": staff, "model": model, "routing": routing, "operations": _operations(conn, since),
              "pauses": downtime.pauses(conn, since)}
    report["potential"] = potential(report)
    return report


# --- Staff ------------------------------------------------------------------------------------------------------

def _staff(conn: sqlite3.Connection, since: str) -> dict:
    spans = emergency.intervals(conn)  # Version 8.1: fire alarm time is not waiting time
    mins = lambda a, b: emergency.net_minutes(a, b, spans)  # noqa: E731
    people = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, first_name, last_name, department, role, autopilot FROM staff")}
    # work time: from the person's last 'claimed' before their 'completed' on the same request
    work: dict[int, list[float]] = defaultdict(list)
    dept_work: dict[str, list[float]] = defaultdict(list)
    for r in conn.execute("""
        SELECT c.staff_id, r.department, c.created_at AS done,
               (SELECT MAX(k.created_at) FROM request_events k WHERE k.request_id = c.request_id
                AND k.kind = 'claimed' AND k.created_at <= c.created_at) AS claimed
        FROM request_events c JOIN service_requests r ON r.id = c.request_id
        WHERE c.kind = 'completed' AND c.created_at >= ? AND c.staff_id IS NOT NULL""", (since,)):
        m = mins(r["claimed"], r["done"])
        if m is not None:
            work[r["staff_id"]].append(m)
            dept_work[r["department"]].append(m)
    alerts: dict[int, Counter] = defaultdict(Counter)
    reaction: dict[int, list[float]] = defaultdict(list)
    skip = downtime.paused_requests(conn)  # Version 7.9: work closed by an operating pause is not counted
    for a in conn.execute("SELECT staff_id, request_id, status, created_at, answered_at FROM alerts WHERE created_at >= ?",
                          (since,)):
        if a["request_id"] in skip:
            continue
        alerts[a["staff_id"]][a["status"]] += 1
        if a["status"] in ("accepted", "declined") and (m := mins(a["created_at"], a["answered_at"])) is not None:
            reaction[a["staff_id"]].append(m)
    corrections = Counter(r["staff_id"] for r in conn.execute(
        "SELECT staff_id, request_id FROM request_events WHERE kind = 'reassigned' AND created_at >= ?", (since,))
        if r["request_id"] not in skip)
    dept_median = {d: _stats(v)["median"] for d, v in dept_work.items()}

    rows = []
    for sid, p in people.items():
        w = _stats(work.get(sid, []))
        answered = alerts[sid]["accepted"] + alerts[sid]["declined"]
        # reference: the median of the person's own department (night porter: all tasks, his department has none)
        own_ref = dept_median.get(p["department"]) or _stats([m for v in dept_work.values() for m in v])["median"]
        speed = round(own_ref / w["median"], 2) if w["median"] and own_ref and w["n"] >= MIN_TASKS else None
        rows.append({
            "id": sid, "name": f"{p['first_name']} {p['last_name']}", "department": p["department"], "role": p["role"],
            "simulated": bool(p["autopilot"]), "completed": w["n"], "work": w, "speed_index": speed,
            "alerts": answered + alerts[sid]["pending"], "accepted": alerts[sid]["accepted"],
            "acceptance": round(alerts[sid]["accepted"] / answered, 3) if answered else None,
            "reaction": _stats(reaction.get(sid, [])), "corrections": corrections.get(sid, 0),
        })
    rows.sort(key=lambda r: (-r["completed"], r["name"]))
    ranked = [r for r in rows if r["completed"] >= MIN_TASKS]
    return {
        "people": rows,
        "most_completed": rows[0]["name"] if rows and rows[0]["completed"] else None,
        "fastest": max(ranked, key=lambda r: r["speed_index"] or 0)["name"] if ranked else None,
        "quickest_reaction": min((r for r in rows if r["reaction"]["n"] >= MIN_TASKS),
                                 key=lambda r: r["reaction"]["median"], default={"name": None})["name"],
        "department_median": dept_median,
    }


# --- Model speed (qwen via the simulated guests) -----------------------------------------------------------

def _model(conn: sqlite3.Connection, since: str) -> dict:
    rows = [dict(r) for r in conn.execute(
        "SELECT created_at, scenario, language, latency_ms, status, outcome FROM guest_messages "
        "WHERE created_at >= ? AND latency_ms IS NOT NULL", (since,))]
    seconds = [r["latency_ms"] / 1000 for r in rows]
    bins = []
    for lo, hi in LATENCY_BINS:
        bins.append({"label": f"{lo}–{hi} s" if hi else f"> {lo} s",
                     "count": sum(1 for s in seconds if s >= lo and (hi is None or s < hi))})
    per_day: dict[str, list[float]] = defaultdict(list)
    per_scenario: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        per_day[r["created_at"][:10]].append(r["latency_ms"] / 1000)
        per_scenario[r["scenario"]].append(r["latency_ms"] / 1000)
    skipped = conn.execute("SELECT COUNT(*) FROM guest_messages WHERE created_at >= ? AND status = 'skipped'",
                           (since,)).fetchone()[0]
    return {
        "answers": len(rows), "seconds": _stats(seconds), "bins": bins,
        "errors": sum(1 for r in rows if r["outcome"] == "error"), "skipped": skipped,
        "by_day": [{"day": d, **_stats(v)} for d, v in sorted(per_day.items())],
        "by_scenario": sorted(({"scenario": s, **_stats(v)} for s, v in per_scenario.items()),
                              key=lambda x: -(x["median"] or 0)),
    }


# --- Routing quality --------------------------------------------------------------------------------------------

def _routing(conn: sqlite3.Connection, since: str) -> dict:
    rows = [dict(r) for r in conn.execute(
        "SELECT created_at, scenario, language, expected, departments, outcome FROM guest_messages "
        # Version 11: a run that timed out made no routing decision – it counts as an outage (see _model), not as wrong
        "WHERE created_at >= ? AND outcome IS NOT NULL AND outcome != 'error'", (since,))]
    confusion = {e: Counter() for e in TARGETS}
    per_day: dict[str, Counter] = defaultdict(Counter)
    per_scenario: dict[str, Counter] = defaultdict(Counter)
    per_language: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        got = json.loads(r["departments"] or "[]") or ["none"]
        for g in got:
            confusion.setdefault(r["expected"], Counter())[g] += 1
        ok = r["outcome"] == "correct"
        for bucket in (per_day[r["created_at"][:10]], per_scenario[r["scenario"]], per_language[r["language"]]):
            bucket["total"] += 1
            bucket["correct"] += ok

    def rate(c: Counter) -> dict:
        return {"total": c["total"], "correct": c["correct"], "accuracy": round(c["correct"] / c["total"], 3)}

    team = [dict(r) for r in conn.execute("""
        SELECT substr(e.created_at, 1, 10) AS day, COUNT(*) AS n FROM request_events e
        JOIN service_requests r ON r.id = e.request_id
        WHERE e.kind = 'reassigned' AND e.created_at >= ? AND r.created_by = 'agent' GROUP BY day ORDER BY day""", (since,))]
    graded = len(rows)
    correct = sum(1 for r in rows if r["outcome"] == "correct")
    return {
        "graded": graded, "correct": correct, "accuracy": round(correct / graded, 3) if graded else None,
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "by_day": [{"day": d, **rate(c)} for d, c in sorted(per_day.items())],
        "by_scenario": sorted(({"scenario": s, **rate(c)} for s, c in per_scenario.items()), key=lambda x: x["accuracy"]),
        "by_language": sorted(({"language": s, **rate(c)} for s, c in per_language.items()), key=lambda x: x["accuracy"]),
        "confusion": {"labels": TARGETS, "rows": [[confusion.get(e, Counter())[g] for g in TARGETS] for e in TARGETS]},
        "team_corrections": team,
    }


# --- Operations: where do guests wait? ----------------------------------------------------------------------

def _operations(conn: sqlite3.Connection, since: str) -> dict:
    spans = emergency.intervals(conn)  # Version 8.1: fire alarm time is not waiting time
    mins = lambda a, b: emergency.net_minutes(a, b, spans)  # noqa: E731
    rows = [dict(r) for r in conn.execute("""
        SELECT r.department, r.created_at,
               (SELECT MIN(e.created_at) FROM request_events e WHERE e.request_id = r.id AND e.kind = 'claimed') AS claimed
        FROM service_requests r WHERE r.created_at >= ? AND r.status != 'cancelled'""", (since,))]
    by_hour: dict[int, list[float]] = defaultdict(list)
    by_dept: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if (m := mins(r["created_at"], r["claimed"])) is not None:
            by_hour[datetime.fromisoformat(r["created_at"]).hour].append(m)
            by_dept[r["department"]].append(m)
    return {
        "requests": len(rows),
        "reaction_by_hour": [{"hour": h, **_stats(by_hour.get(h, []))} for h in range(24)],
        "reaction_by_department": [{"department": d, "label": DEPARTMENTS.get(d, d), **_stats(v)}
                                   for d, v in sorted(by_dept.items())],
    }


# --- Improvement potential: fixed rules over the numbers ----------------------------------------------------

def potential(r: dict) -> list[dict]:
    """Each item: area, finding, suggestion, weight (higher = more important). Sorted by weight."""
    out: list[dict] = []
    routing, model, staff, ops = r["routing"], r["model"], r["staff"], r["operations"]
    for s in routing["by_scenario"]:
        if s["total"] >= 2 and s["accuracy"] < 0.9:
            out.append({"area": "Routing", "weight": round((1 - s["accuracy"]) * s["total"], 2),
                        "finding": f"Szenario „{s['scenario']}“: nur {s['correct']}/{s['total']} richtig zugeordnet.",
                        "suggestion": "Hausregel an allen Entscheidungsstellen + Kern-Testfall (wie Glühbirne, Abfluss)."})
    labels = routing["confusion"]["labels"]
    for i, exp in enumerate(labels):
        for j, got in enumerate(labels):
            n = routing["confusion"]["rows"][i][j]
            if i != j and n >= 2:
                out.append({"area": "Routing", "weight": n,
                            "finding": f"{n}× erwartet {DEPARTMENTS.get(exp, 'kein Ticket')}, KI wählte "
                                       f"{DEPARTMENTS.get(got, 'kein Ticket')}.",
                            "suggestion": "Abgrenzung der beiden Abteilungen in Intent-Beschreibung und Spezialisten-Rollen schärfen."})
    for lang in routing["by_language"]:
        if lang["total"] >= 3 and lang["accuracy"] < 0.85:
            out.append({"area": "Sprachen", "weight": round((1 - lang["accuracy"]) * lang["total"], 2),
                        "finding": f"Sprache {lang['language']}: {lang['correct']}/{lang['total']} richtig.",
                        "suggestion": "Schlüsselwörter und Testfälle in dieser Sprache ergänzen."})
    p90 = model["seconds"]["p90"]
    if p90 and p90 > 20:
        out.append({"area": "Modell", "weight": round(p90 / 10, 2),
                    "finding": f"Antwortzeit p90 {p90:.0f} s – jede zehnte Antwort dauert länger.",
                    "suggestion": "Ausreißer im AI Lab (Agent-Läufe) ansehen: zu viele Modellaufrufe? Kleineres Modell oder "
                                  "Workflow statt Hybrid für einfache Anfragen."})
    if model["errors"]:
        out.append({"area": "Modell", "weight": model["errors"] * 2,
                    "finding": f"{model['errors']} Lauf/Läufe mit Fehler oder Zeitüberschreitung.",
                    "suggestion": "Fehlertext im Tagesbericht prüfen; ggf. Zeitlimit oder Modellaufrufe begrenzen."})
    if model["skipped"]:
        out.append({"area": "Modell", "weight": model["skipped"],
                    "finding": f"{model['skipped']} Gästenachricht(en) übersprungen – das Modell kam nicht hinterher.",
                    "suggestion": "Schnelleres Modell oder weniger Gäste gleichzeitig."})
    for d in ops["reaction_by_department"]:
        if d["p90"] and d["p90"] > 30:
            out.append({"area": "Betrieb", "weight": round(d["p90"] / 15, 2),
                        "finding": f"{d['label']}: Reaktionszeit p90 {d['p90']:.0f} min.",
                        "suggestion": "Besetzung zu den Spitzenzeiten prüfen (Reaktion nach Uhrzeit)."})
    worst = max((h for h in ops["reaction_by_hour"] if h["n"] >= 3), key=lambda h: h["median"] or 0, default=None)
    if worst and worst["median"] and worst["median"] > 10:
        out.append({"area": "Betrieb", "weight": round(worst["median"] / 10, 2),
                    "finding": f"Um {worst['hour']} Uhr warten Anfragen am längsten (Median {worst['median']:.0f} min).",
                    "suggestion": "Schichtübergabe oder Pausen zu dieser Stunde prüfen."})
    for p in staff["people"]:
        if p["acceptance"] is not None and p["alerts"] >= 5 and p["acceptance"] < 0.5:
            out.append({"area": "Team", "weight": round((1 - p["acceptance"]) * p["alerts"] / 5, 2),
                        "finding": f"{p['name']} nimmt nur {p['acceptance'] * 100:.0f} % der Alarme an ({p['alerts']} Alarme).",
                        "suggestion": "Oft beschäftigt, wenn alarmiert wird – Verteilung der Aufgaben oder Besetzung prüfen."})
    return sorted(out, key=lambda x: -x["weight"])[:12]
