"""Daily report (Version 7.3): how did the hotel day go – for the guests, the team and the AI?

Learning notes
- Everything is computed from data the hotel stores anyway: requests and their activity log (claimed,
  completed, reassigned, escalated), alerts, simulated guest messages with their graded outcome, arrivals
  and check-ins. No extra tracking, no language model – plain SQL and arithmetic.
- Times are measured on the hotel clock, so a time-lapse day has the same numbers as a real one.
- Medians and the 90th percentile say more than averages: one request that waited all night would distort
  the average, while p90 shows "how bad is it for the unluckiest tenth".
- "Findings" are fixed rules over the numbers (e.g. "requests arrived while nobody of the department was on
  shift"). They point at what to change – staffing, a house rule, a test case.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from app.hotel import clock, downtime, emergency, guest_sim, staff_sim

DEPARTMENTS = {"housekeeping": "Housekeeping", "maintenance": "Technik", "front_desk": "Rezeption"}
LANG_NAMES = {"de": "Deutsch", "en": "Englisch", "fr": "Französisch", "es": "Spanisch", "it": "Italienisch"}


def _minutes(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60


def _stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "avg": None, "median": None, "p90": None, "max": None}
    v = sorted(values)

    def pct(p: float) -> float:
        k = (len(v) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(v) - 1)
        return v[lo] + (v[hi] - v[lo]) * (k - lo)

    return {"n": len(v), "avg": round(sum(v) / len(v), 1), "median": round(pct(0.5), 1), "p90": round(pct(0.9), 1),
            "max": round(v[-1], 1)}


def _on_shift(staff: list, department: str, at: time) -> bool:
    """Is anyone who handles this department (own staff or a stand-in like the night porter) on shift?"""
    return any(s.handles(department) and (shift := staff_sim.shift_of(s)) is not None and shift.covers(at)
               for s in staff)


def build(conn: sqlite3.Connection, day: date) -> dict:
    spans = emergency.intervals(conn)  # Version 8.1: fire alarm time is not waiting time

    def mins(a: str | None, b: str | None) -> float | None:
        return emergency.net_minutes(a, b, spans)

    start, end = datetime.combine(day, time(0)).isoformat(), datetime.combine(day + timedelta(days=1), time(0)).isoformat()
    rows = conn.execute("""
        SELECT r.id, r.department, r.category, r.description, r.priority, r.status, r.created_at, r.completed_at,
               r.created_by, r.room_number, r.resolution_note,
               (SELECT MIN(e.created_at) FROM request_events e WHERE e.request_id = r.id AND e.kind = 'claimed') AS claimed_at,
               (SELECT COUNT(*) FROM request_events e WHERE e.request_id = r.id AND e.kind = 'reassigned') AS reassigned,
               (SELECT COUNT(*) FROM request_events e WHERE e.request_id = r.id AND e.kind = 'escalated') AS escalated
        FROM service_requests r WHERE r.created_at >= ? AND r.created_at < ? ORDER BY r.created_at""",
                        (start, end)).fetchall()
    requests = [dict(r) for r in rows if r["status"] != "cancelled"]
    horizon = min(end, clock.now(conn).isoformat(timespec="seconds"))  # a running day is measured until now
    paused = {r["id"] for r in rows if r["resolution_note"] == downtime.PAUSE_NOTE}  # Version 7.9: not counted
    cancelled = len(rows) - len(requests) - len(paused)
    skip = downtime.paused_requests(conn)

    def source(r: dict) -> str:
        if r["category"] == "departure_cleaning":
            return "Abreise"
        if r["category"] == "device_fault":
            return "Haus (automatisch)"
        return {"agent": "KI-Rezeption", "staff": "Team", "seed": "Startdaten"}.get(r["created_by"], r["created_by"])

    reaction = [m for r in requests if (m := mins(r["created_at"], r["claimed_at"])) is not None]
    completion = [m for r in requests if (m := mins(r["created_at"], r["completed_at"])) is not None]
    open_at_end = [r for r in requests if not r["completed_at"] or r["completed_at"] >= end]

    by_dept = []
    for dept, label in DEPARTMENTS.items():
        mine = [r for r in requests if r["department"] == dept]
        by_dept.append({
            "department": dept, "label": label, "requests": len(mine),
            "done": sum(1 for r in mine if r["completed_at"] and r["completed_at"] < end),
            "open_at_end": sum(1 for r in mine if r in open_at_end),
            "reaction": _stats([m for r in mine if (m := mins(r["created_at"], r["claimed_at"])) is not None]),
            "completion": _stats([m for r in mine if (m := mins(r["created_at"], r["completed_at"])) is not None]),
        })

    hourly = [0] * 24
    for r in requests:
        hourly[datetime.fromisoformat(r["created_at"]).hour] += 1

    # The longest waits until someone took the request (or until the end of the day, if nobody did)
    waits = []
    for r in requests:
        until = r["claimed_at"] or min(horizon, r["completed_at"] or horizon)
        waits.append({"id": r["id"], "room": r["room_number"], "department": r["department"],
                      "created_at": r["created_at"], "minutes": round(mins(r["created_at"], until) or 0),
                      "claimed": r["claimed_at"] is not None, "description": r["description"][:100]})
    waits = sorted(waits, key=lambda w: -w["minutes"])[:5]

    events = Counter(r["kind"] for r in conn.execute(
        "SELECT kind, request_id FROM request_events WHERE created_at >= ? AND created_at < ?", (start, end))
        if r["request_id"] not in skip)
    reassigned = [dict(r) for r in conn.execute("""
        SELECT e.request_id, e.from_department, e.to_department, e.text, r.created_by, r.description
        FROM request_events e JOIN service_requests r ON r.id = e.request_id
        WHERE e.kind = 'reassigned' AND e.created_at >= ? AND e.created_at < ? ORDER BY e.id""", (start, end))
        if r["request_id"] not in skip]

    # Simulated guests and the AI (Version 7.2)
    messages = [dict(r) for r in conn.execute(
        "SELECT * FROM guest_messages WHERE created_at >= ? AND created_at < ? ORDER BY id", (start, end))]
    graded = [m for m in messages if m["outcome"] and m["outcome"] != "error"]  # Version 11: a timeout is no decision
    failed = [m for m in messages if m["outcome"] == "error"]
    per = defaultdict(lambda: {"total": 0, "correct": 0})
    per_lang = defaultdict(lambda: {"total": 0, "correct": 0})
    for m in graded:
        for bucket in (per[m["scenario"].split(":")[0]], per_lang[m["language"]]):
            bucket["total"] += 1
            bucket["correct"] += m["outcome"] == "correct"
    ai = {
        "messages": len(messages), "graded": len(graded), "correct": sum(m["outcome"] == "correct" for m in graded),
        "accuracy": round(sum(m["outcome"] == "correct" for m in graded) / len(graded), 3) if graded else None,
        "outcomes": dict(Counter(m["outcome"] for m in graded + failed)), "failed": len(failed),
        "skipped": sum(m["status"] == "skipped" for m in messages),
        "latency_s": _stats([m["latency_ms"] / 1000 for m in graded + failed if m["latency_ms"]]),
        "by_scenario": [{"scenario": k, "expected": guest_sim.SCENARIO_BY_ID[k].expected if k in guest_sim.SCENARIO_BY_ID else None,
                         **v, "accuracy": round(v["correct"] / v["total"], 3)} for k, v in sorted(per.items())],
        "by_language": [{"language": k, **v, "accuracy": round(v["correct"] / v["total"], 3)} for k, v in sorted(per_lang.items())],
        "mistakes": [{"time": m["created_at"][11:16], "room": m["room_number"], "language": m["language"],
                      "message": m["message"], "expected": m["expected"],
                      "got": json.loads(m["departments"] or "[]"), "outcome": m["outcome"],
                      "error": (m["error"] or "")[:160] or None}
                     for m in graded + failed if m["outcome"] != "correct"][:10],
    }

    # Lobby: from arrival to check-in
    arrivals = [dict(r) for r in conn.execute(
        "SELECT id, room_number, arrived_at, checked_in_at, status FROM bookings WHERE arrived_at >= ? AND arrived_at < ?",
        (start, end))]
    lobby = {"arrivals": len(arrivals),
             "checked_in": sum(1 for a in arrivals if a["checked_in_at"]),
             "wait": _stats([m for a in arrivals if (m := mins(a["arrived_at"], a["checked_in_at"])) is not None]),
             "still_waiting": sum(1 for a in arrivals if a["status"] == "confirmed")}

    staff = [{"name": f"{r['first_name']} {r['last_name'][0]}.", "department": r["department"], "completed": r["n"]}
             for r in conn.execute("""
                 SELECT s.first_name, s.last_name, s.department, COUNT(*) AS n FROM request_events e
                 JOIN staff s ON s.id = e.staff_id WHERE e.kind = 'completed' AND e.created_at >= ? AND e.created_at < ?
                 GROUP BY s.id ORDER BY n DESC""", (start, end))]

    now = clock.now(conn)
    report = {
        "date": day.isoformat(),
        "as_of": now.strftime("%H:%M") if now.date() == day else None,  # the day is still running
        "totals": {"requests": len(requests), "cancelled": cancelled, "paused": len(paused), "open_at_end": len(open_at_end),
                   "by_source": dict(Counter(source(r) for r in requests)),
                   "escalations": events.get("escalated", 0), "declined_alerts": events.get("declined", 0),
                   "reassigned": len(reassigned)},
        "reaction": _stats(reaction), "completion": _stats(completion), "departments": by_dept, "hourly": hourly,
        "longest_waits": waits, "reassigned": reassigned, "ai": ai, "lobby": lobby, "staff": staff,
        "pauses": downtime.pauses(conn, start, end),
    }
    from app.hotel import team

    staff_list = team.list_staff(conn)
    stand_ins = {s.id: s for s in staff_list if s.covers}
    report["stand_in"] = [{"name": f"{r['first_name']} {r['last_name'][0]}.", "department": r["department"], "completed": r["n"]}
                          for r in conn.execute(f"""
        SELECT s.first_name, s.last_name, r.department, COUNT(*) AS n FROM request_events e
        JOIN staff s ON s.id = e.staff_id JOIN service_requests r ON r.id = e.request_id
        WHERE e.kind = 'completed' AND e.created_at >= ? AND e.created_at < ? AND r.department != s.department
          AND s.id IN ({",".join("?" * len(stand_ins)) or "NULL"})
        GROUP BY s.id, r.department""", (start, end, *stand_ins))]
    report["findings"] = findings(report, requests, staff_list)
    return report


def findings(report: dict, requests: list[dict], staff: list) -> list[str]:
    """Fixed rules over the numbers – what deserves attention."""
    out = [downtime.describe(p) + " – nicht in den Zahlen." for p in report.get("pauses", [])]
    for s in report.get("stand_in", []):
        out.append(f"Nachtdienst: {s['name']} hat {s['completed']} {DEPARTMENTS.get(s['department'], s['department'])}-"
                   f"Anfrage(n) übernommen, während die Abteilung nicht im Haus war.")
    for dept, label in DEPARTMENTS.items():
        outside = [r for r in requests if r["department"] == dept
                   and not _on_shift(staff, dept, datetime.fromisoformat(r["created_at"]).time())]
        if outside:
            hours = sorted({datetime.fromisoformat(r["created_at"]).strftime("%H") + " Uhr" for r in outside})
            out.append(f"{len(outside)} {label}-Anfrage(n) kamen, als niemand von {label} Schicht hatte "
                       f"({', '.join(hours[:4])}) – sie warten bis zum nächsten Schichtbeginn.")
    p90 = report["reaction"]["p90"]
    if p90 is not None and p90 > 30:
        out.append(f"Reaktionszeit p90 {p90:.0f} min: jede zehnte Anfrage wartete länger als eine halbe Stunde.")
    if report["totals"]["escalations"]:
        out.append(f"{report['totals']['escalations']} Eskalation(en): Alarme blieben unbeantwortet (Pause, alle beschäftigt).")
    ai = report["ai"]
    if ai["graded"]:
        wrong = [s for s in ai["by_scenario"] if s["accuracy"] < 1]
        text = f"KI-Zuordnung: {ai['accuracy'] * 100:.0f} % richtig ({ai['correct']}/{ai['graded']})"
        if wrong:
            worst = min(wrong, key=lambda s: s["accuracy"])
            text += (f"; am schwächsten „{worst['scenario']}“ ({worst['correct']}/{worst['total']}) – Kandidat für eine "
                     f"Hausregel und einen Kern-Testfall")
        out.append(text + ".")
    if ai["failed"]:
        out.append(f"{ai['failed']} Gästenachricht(en) ohne Antwort: Das Modell brauchte zu lange (z. B. weil ein anderes "
                   "Programm es gleichzeitig nutzte).")
    if ai["skipped"]:
        out.append(f"{ai['skipped']} Gästenachricht(en) übersprungen: Die Uhr lief schneller, als das Modell antworten konnte.")
    if report["lobby"]["wait"]["max"] and report["lobby"]["wait"]["max"] > 60:
        out.append(f"Längste Wartezeit in der Lobby: {report['lobby']['wait']['max']:.0f} min (Zimmer noch nicht gereinigt).")
    if report["totals"]["open_at_end"]:
        out.append(f"{report['totals']['open_at_end']} Anfrage(n) sind noch nicht erledigt (Stand {report['as_of']})."
                   if report["as_of"] else
                   f"{report['totals']['open_at_end']} Anfrage(n) waren am Tagesende noch nicht erledigt.")
    return out or ["Keine Auffälligkeiten."]


def _fmt(v: float | None, unit: str = " min") -> str:
    return "–" if v is None else f"{v:.0f}{unit}"


def to_markdown(r: dict, title: str | None = None) -> str:
    t, ai, lobby = r["totals"], r["ai"], r["lobby"]
    lines = [f"# {title or 'Tagesbericht'} – {date.fromisoformat(r['date']):%d.%m.%Y}"
             + (f" (Stand {r['as_of']} Uhr, Tag läuft noch)" if r.get("as_of") else ""), "",
             "## Auffälligkeiten", "", *[f"- {f}" for f in r["findings"]], "",
             "## Überblick", "",
             "| Kennzahl | Wert |", "|---|---|",
             f"| Anfragen | {t['requests']} ({', '.join(f'{k} {v}' for k, v in t['by_source'].items()) or '–'}) |",
             f"| Reaktion (bis jemand übernimmt) | Median {_fmt(r['reaction']['median'])} · p90 {_fmt(r['reaction']['p90'])} |",
             f"| Erledigung (ab Anfrage) | Median {_fmt(r['completion']['median'])} · p90 {_fmt(r['completion']['p90'])} |",
             f"| {'Noch offen' if r.get('as_of') else 'Am Tagesende offen'} | {t['open_at_end']} |",
             f"| Eskalationen · abgelehnte Alarme | {t['escalations']} · {t['declined_alerts']} |",
             f"| Umgeleitet (falsche Abteilung) | {t['reassigned']} |",
             f"| KI-Zuordnung (simulierte Gäste) | "
             + (f"{ai['accuracy'] * 100:.0f} % ({ai['correct']}/{ai['graded']}), Antwortzeit Median "
                f"{_fmt(ai['latency_s']['median'], ' s')}" if ai["graded"] else "–") + " |",
             f"| Lobby | {lobby['arrivals']} Ankünfte · Wartezeit Median {_fmt(lobby['wait']['median'])}, "
             f"max {_fmt(lobby['wait']['max'])} · {lobby['still_waiting']} warten noch |", "",
             "## Abteilungen", "", "| Abteilung | Anfragen | erledigt | offen | Reaktion Median / p90 | Erledigung Median / p90 |",
             "|---|---|---|---|---|---|"]
    for d in r["departments"]:
        lines.append(f"| {d['label']} | {d['requests']} | {d['done']} | {d['open_at_end']} | "
                     f"{_fmt(d['reaction']['median'])} / {_fmt(d['reaction']['p90'])} | "
                     f"{_fmt(d['completion']['median'])} / {_fmt(d['completion']['p90'])} |")
    lines += ["", "## Anfragen pro Stunde", "", "```"]
    peak = max(r["hourly"]) or 1
    lines += [f"{h:02d} {'█' * round(n / peak * 30)} {n}" for h, n in enumerate(r["hourly"]) if n] or ["(keine)"]
    lines += ["```", "", "## Längste Wartezeiten", ""]
    lines += [f"- #{w['id']} Zimmer {w['room']} ({DEPARTMENTS.get(w['department'], w['department'])}, "
              f"{w['created_at'][11:16]}): {w['minutes']} min{'' if w['claimed'] else (' – noch niemand' if r.get('as_of') else ' – bis Tagesende niemand')} · "
              f"{w['description']}" for w in r["longest_waits"]] or ["- –"]
    if ai["graded"]:
        lines += ["", "## KI-Rezeption und simulierte Gäste", "", "| Szenario | erwartet | richtig |", "|---|---|---|"]
        lines += [f"| {s['scenario']} | {DEPARTMENTS.get(s['expected'], 'kein Ticket')} | {s['correct']}/{s['total']} |"
                  for s in ai["by_scenario"]]
        lines += ["", "| Sprache | richtig |", "|---|---|"]
        lines += [f"| {LANG_NAMES.get(s['language'], s['language'])} | {s['correct']}/{s['total']} |" for s in ai["by_language"]]
        if ai["mistakes"]:
            lines += ["", "Fehler:", ""]
            lines += [f"- {m['time']} Zimmer {m['room']} ({m['language']}): „{m['message']}“ – erwartet "
                      f"{DEPARTMENTS.get(m['expected'], 'kein Ticket')}, KI: "
                      f"{' + '.join(DEPARTMENTS.get(d, d) for d in m['got']) or 'kein Ticket'} ({m['outcome']}"
                      + (f": {m['error']}" if m.get("error") else "") + ")"
                      for m in ai["mistakes"]]
    if r["staff"]:
        lines += ["", "## Erledigt pro Person", ""] + [f"- {s['name']}: {s['completed']}" for s in r["staff"]]
    return "\n".join(lines) + "\n"


def comparison_markdown(reports: dict[str, dict], day: date) -> str:
    """Several architectures, the same simulated day – side by side."""
    modes = list(reports)
    row = lambda label, fn: f"| {label} | " + " | ".join(fn(reports[m]) for m in modes) + " |"  # noqa: E731
    lines = [f"# Tagesvergleich der Architekturen – {day:%d.%m.%Y}", "",
             "Gleicher Tag, gleiche Gäste, gleiche Mitarbeiter-Regeln – nur die KI-Architektur unterscheidet sich.", "",
             "| Kennzahl | " + " | ".join(modes) + " |", "|---" * (len(modes) + 1) + "|",
             row("KI-Zuordnung richtig", lambda r: f"{r['ai']['accuracy'] * 100:.0f} % ({r['ai']['correct']}/{r['ai']['graded']})"
                 if r["ai"]["graded"] else "–"),
             row("davon falsche Abteilung", lambda r: str(r["ai"]["outcomes"].get("wrong_department", 0))),
             row("kein Ticket, obwohl nötig", lambda r: str(r["ai"]["outcomes"].get("missing_ticket", 0))),
             row("unnötiges Ticket", lambda r: str(r["ai"]["outcomes"].get("unexpected_ticket", 0))),
             row("Rückfrage / Fehler", lambda r: f"{r['ai']['outcomes'].get('confirmation', 0)} / {r['ai']['outcomes'].get('error', 0)}"),
             row("Antwortzeit Median / p90", lambda r: f"{_fmt(r['ai']['latency_s']['median'], ' s')} / {_fmt(r['ai']['latency_s']['p90'], ' s')}"),
             row("Reaktion Team Median / p90", lambda r: f"{_fmt(r['reaction']['median'])} / {_fmt(r['reaction']['p90'])}"),
             row("Umgeleitet (Team)", lambda r: str(r["totals"]["reassigned"])),
             row("Am Tagesende offen", lambda r: str(r["totals"]["open_at_end"])), ""]
    for m in modes:
        mistakes = reports[m]["ai"]["mistakes"]
        if mistakes:
            lines += [f"## Fehler {m}", ""] + [
                f"- {x['time']} ({x['language']}) „{x['message']}“ – erwartet {DEPARTMENTS.get(x['expected'], 'kein Ticket')}, "
                f"KI: {' + '.join(DEPARTMENTS.get(d, d) for d in x['got']) or 'kein Ticket'} ({x['outcome']}"
                + (f": {x['error']}" if x.get("error") else "") + ")" for x in mistakes] + [""]
    return "\n".join(lines) + "\n"
