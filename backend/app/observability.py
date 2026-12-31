"""Operation & monitoring (Version 11): keep every agent run, export it, and notice when quality slips.

Learning notes
- Until now runs lived in memory: a restart forgot them, and nobody could say "last week it was faster". Runs now go
  into their own SQLite file, separate from the hotel's data – operational data has another lifetime (deleted after
  `trace_retention_days`) and nobody needs it to run the hotel.
- **What is kept is a privacy decision.** Card numbers, phone numbers, e-mail addresses are masked before writing. The
  export leaves out what guests wrote unless asked for explicitly.
- **OpenTelemetry** is the common language of monitoring tools: a trace is a tree of spans. The attribute names follow
  the GenAI conventions (`gen_ai.*`), so Jaeger, Grafana Tempo or Langfuse understand the file without an adapter.
- **Drift** is measured by comparing a recent window with the time before it. Single bad runs are noise: a warning
  needs enough runs in both windows AND a difference that chance does not explain (two-proportion z-test).
"""

import hashlib
import json
import math
import re
import sqlite3
import threading
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.agent.trace import Trace, TraceStore
from app.hotel.repository import _SENSITIVE

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, started_at TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL, duration_ms REAL,
    model TEXT, architecture TEXT, intent TEXT, intent_source TEXT, language TEXT, channel TEXT,
    input_tokens INTEGER, output_tokens INTEGER, model_calls INTEGER, tool_calls INTEGER, tool_errors INTEGER,
    retried INTEGER, blocked INTEGER, data TEXT NOT NULL,
    served_from TEXT, topic TEXT, first_token_ms REAL, restarts INTEGER, waited INTEGER
);
CREATE INDEX IF NOT EXISTS idx_runs_started ON runs(started_at);
"""
ADDED = {"served_from": "TEXT", "topic": "TEXT", "first_token_ms": "REAL", "restarts": "INTEGER", "waited": "INTEGER"}  # Version 12
SERVED = ("checked", "command", "take_back", "wish", "plan", "small", "not_known", "lookup", "model", "fallback")
MIN_RUNS = 20  # per window – below that every number is chance
Z = 2.58  # 99 %


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CONTENT = ("user_input", "final_answer", "error", "intent_summary", "plan", "confirmation", "validation")


def _mask_match(m: re.Match) -> str:
    """The phone pattern also matches "2026-12-10 2026-12-12" – dates stay readable."""
    rest = _ISO_DATE.sub("", m.group(0))
    return m.group(0) if rest != m.group(0) and sum(c.isdigit() for c in rest) < 7 else "[entfernt]"


def mask_trace(data: dict) -> dict:
    """Only what people or the model wrote – ids and timestamps are needed as they are."""
    return {**data, **{k: mask(data.get(k)) for k in CONTENT},
            "steps": [{**s, **{k: mask(s.get(k)) for k in ("input", "output", "error")}} for s in data["steps"]]}


def mask(value):
    """Contact, payment and identity data never reach the disk."""
    if isinstance(value, str):
        return _SENSITIVE.sub(_mask_match, value)
    if isinstance(value, list):
        return [mask(v) for v in value]
    if isinstance(value, dict):
        return {k: mask(v) for k, v in value.items()}
    return value


def _source(session_id: str) -> str:
    return "simulation" if session_id.startswith("sim-guest-") else "guest"


class PersistentTraceStore(TraceStore):
    """The in-memory store for the running app plus one row per finished run on disk."""

    def __init__(self, path: Path, retention_days: int = 30, max_traces: int = 200):
        super().__init__(max_traces)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        have = {r["name"] for r in self._db.execute("PRAGMA table_info(runs)")}
        for column, kind in ADDED.items():
            if column not in have:
                self._db.execute(f"ALTER TABLE runs ADD COLUMN {column} {kind}")
        self.retention_days = retention_days
        self.purge()

    def purge(self) -> int:
        limit = (datetime.now(timezone.utc) - timedelta(days=self.retention_days)).isoformat()
        with self._lock:
            deleted = self._db.execute("DELETE FROM runs WHERE started_at < ?", (limit,)).rowcount
            self._db.commit()
        return deleted

    def clear(self) -> int:
        self._traces.clear()
        with self._lock:
            deleted = self._db.execute("DELETE FROM runs").rowcount
            self._db.commit()
        return deleted

    def save(self, trace: Trace) -> None:
        tools = [s for s in trace.steps if s.type == "tool_call"]
        row = {"id": trace.id, "started_at": trace.started_at, "source": _source(trace.session_id), "status": trace.status,
               "duration_ms": trace.duration_ms, "model": trace.model, "architecture": trace.architecture, "intent": trace.intent,
               "intent_source": trace.intent_source, "language": trace.language, "channel": trace.channel,
               "input_tokens": trace.tokens.input_tokens, "output_tokens": trace.tokens.output_tokens, "model_calls": trace.iterations,
               "tool_calls": len(tools), "tool_errors": sum(s.status == "error" for s in tools),
               "retried": int(bool(trace.validation and trace.route.count("validate") > 1)),
               "blocked": int("output guard" in (trace.validation or "")),
               "data": json.dumps(mask_trace(trace.model_dump(mode="json")), ensure_ascii=False),
               "served_from": trace.served_from, "topic": trace.topic, "first_token_ms": trace.first_token_ms,
               "restarts": trace.retries, "waited": int(trace.waited)}
        with self._lock:
            self._db.execute(f"INSERT OR REPLACE INTO runs ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            self._db.commit()

    def get(self, trace_id: str) -> Trace | None:
        if (found := super().get(trace_id)) is not None:
            return found
        with self._lock:
            row = self._db.execute("SELECT data FROM runs WHERE id = ?", (trace_id,)).fetchone()
        return Trace.model_validate_json(row["data"]) if row else None

    def list(self, session_id: str | None = None, limit: int = 50) -> "list[Trace]":
        recent = super().list(session_id, limit)
        if session_id is not None or len(recent) >= limit:
            return recent
        known = {t.id for t in recent}
        with self._lock:
            rows = self._db.execute("SELECT id, data FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return (recent + [Trace.model_validate_json(r["data"]) for r in rows if r["id"] not in known])[:limit]

    def rows(self, since: datetime) -> "list[sqlite3.Row]":
        with self._lock:
            return self._db.execute("SELECT * FROM runs WHERE started_at >= ? AND status NOT IN ('running') ORDER BY started_at",
                                    (since.isoformat(),)).fetchall()


# --- Numbers ---------------------------------------------------------------------------------------------------

def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, round((len(v) - 1) * p))]


def _summary(rows: list) -> dict:
    n = len(rows)
    durations = [r["duration_ms"] for r in rows if r["duration_ms"] and r["status"] in ("ok", "waiting")]
    calls = sum(r["tool_calls"] or 0 for r in rows)
    share = lambda k: round(sum(1 for r in rows if k(r)) / n, 4) if n else None  # noqa: E731
    return {"runs": n, "p50_ms": _pct(durations, 0.5), "p95_ms": _pct(durations, 0.95),
            "error_rate": share(lambda r: r["status"] in ("error", "timeout")), "retry_rate": share(lambda r: r["retried"]),
            "blocked": sum(r["blocked"] or 0 for r in rows),
            "tool_error_rate": round(sum(r["tool_errors"] or 0 for r in rows) / calls, 4) if calls else None,
            "tokens_per_run": round(sum((r["input_tokens"] or 0) + (r["output_tokens"] or 0) for r in rows) / n) if n else None,
            "router_share": share(lambda r: r["intent_source"] == "router"),
            "first_word_ms": _pct([r["first_token_ms"] for r in rows if r["first_token_ms"]], 0.5),
            "fallback_rate": share(lambda r: r["served_from"] == "fallback")}


def _served(rows: list) -> list[dict]:
    """Version 12: who gave the answer – and what that means for the waiting time."""
    known = [r for r in rows if r["served_from"]]
    out = []
    for kind in SERVED:
        mine = [r for r in known if r["served_from"] == kind]
        out.append({"kind": kind, "runs": len(mine), "share": round(len(mine) / len(known), 4) if known else None,
                    "p50_ms": _pct([r["duration_ms"] for r in mine if r["duration_ms"]], 0.5),
                    "first_word_ms": _pct([r["first_token_ms"] for r in mine if r["first_token_ms"]], 0.5)})
    return out


def _z(a: float, n: int, b: float, m: int) -> float:
    """Two-proportion z-test: how surprising is the difference if nothing had changed?"""
    p = (a * n + b * m) / (n + m)
    se = math.sqrt(p * (1 - p) * (1 / n + 1 / m))
    return abs(a - b) / se if se else 0.0


def _psi(now: Counter, before: Counter) -> float:
    """Population stability index: do guests ask for other things than before? > 0.25 counts as a clear shift."""
    keys, n, m = set(now) | set(before), sum(now.values()), sum(before.values())
    total = 0.0
    for k in keys:
        p, q = (now[k] + 0.5) / (n + 0.5 * len(keys)), (before[k] + 0.5) / (m + 0.5 * len(keys))
        total += (p - q) * math.log(p / q)
    return round(total, 3)


MIN_FALLBACKS = 3


def warnings(recent: list, before: list) -> list[dict]:
    out = []
    # no comparison needed: without the model the guests only get the emergency kit (Version 12)
    if (without := sum(r["served_from"] == "fallback" for r in recent)) >= MIN_FALLBACKS and without / len(recent) >= 0.03:
        out.append({"kind": "fallback", "level": "high",
                    "text": f"{without} von {len(recent)} Antworten kamen ohne das Sprachmodell zustande. Läuft Ollama?"})
    if len(recent) < MIN_RUNS or len(before) < MIN_RUNS:
        return out
    a, b = _summary(recent), _summary(before)
    for key, label in (("error_rate", "Abbrüche und Fehler"), ("retry_rate", "Antworten, die die Prüfung zurückgewiesen hat")):
        if a[key] > b[key] and a[key] - b[key] >= 0.03 and _z(a[key], len(recent), b[key], len(before)) > Z:
            out.append({"kind": key, "level": "high" if key == "error_rate" else "medium",
                        "text": f"{label}: {a[key] * 100:.0f} % statt vorher {b[key] * 100:.0f} %."})
    if a["p50_ms"] and b["p50_ms"] and a["p50_ms"] > 1.4 * b["p50_ms"] and a["p50_ms"] - b["p50_ms"] > 1500:
        out.append({"kind": "latency", "level": "medium",
                    "text": f"Antworten dauern im Mittel {a['p50_ms'] / 1000:.1f} s statt vorher {b['p50_ms'] / 1000:.1f} s."})
    psi = _psi(Counter(r["intent"] or "?" for r in recent), Counter(r["intent"] or "?" for r in before))
    if psi > 0.25:
        now, old = Counter(r["intent"] for r in recent), Counter(r["intent"] for r in before)
        top = max(now, key=lambda k: now[k] / len(recent) - old[k] / len(before))
        out.append({"kind": "intent_drift", "level": "low",
                    "text": f"Gäste fragen anderes als vorher (PSI {psi}). Am stärksten gewachsen: „{top}“ mit "
                            f"{now[top] / len(recent) * 100:.0f} % statt {old[top] / len(before) * 100:.0f} %."})
    return out


def report(store: PersistentTraceStore, days: int = 14, recent_hours: int = 24, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = store.rows(now - timedelta(days=days))
    split = (now - timedelta(hours=recent_hours)).isoformat()
    recent, before = [r for r in rows if r["started_at"] >= split], [r for r in rows if r["started_at"] < split]
    per_day: dict[str, list] = defaultdict(list)
    for r in rows:
        per_day[datetime.fromisoformat(r["started_at"]).astimezone().date().isoformat()].append(r)
    today = now.astimezone().date()
    tools: dict[str, dict] = defaultdict(lambda: {"calls": 0, "errors": 0, "ms": []})
    for r in rows:
        for s in json.loads(r["data"])["steps"]:
            if s["type"] == "tool_call":
                t = tools[s["name"]]
                t["calls"] += 1
                t["errors"] += s["status"] == "error"
                if s["duration_ms"] and s["status"] == "ok":
                    t["ms"].append(s["duration_ms"])
    return {
        "days": days, "recent_hours": recent_hours, "min_runs": MIN_RUNS, "retention_days": store.retention_days,
        "total": _summary(rows), "recent": _summary(recent), "before": _summary(before), "warnings": warnings(recent, before),
        "series": [{"day": d, **_summary(per_day.get(d, []))}
                   for d in ((today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1))],
        "sources": dict(Counter(r["source"] for r in rows)),
        "served": _served(rows), "restarts": sum(r["restarts"] or 0 for r in rows),
        "topics": [{"topic": k, "runs": n} for k, n in Counter(r["topic"] for r in rows if r["topic"]).most_common(8)],
        "intents": [{"intent": k or "?", "runs": n} for k, n in Counter(r["intent"] for r in rows).most_common()],
        "tools": sorted(({"tool": k, "calls": v["calls"], "error_rate": round(v["errors"] / v["calls"], 3),
                          "p50_ms": _pct(v["ms"], 0.5)} for k, v in tools.items()), key=lambda t: -t["calls"]),
    }


# --- OpenTelemetry (OTLP/JSON) ----------------------------------------------------------------------------------

def _hex(text: str, length: int) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:length]


def _nano(iso: str, plus_ms: float = 0) -> str:
    return str(int(datetime.fromisoformat(iso).timestamp() * 1000 + plus_ms) * 1_000_000)


def _attributes(values: dict) -> list[dict]:
    out = []
    for key, v in values.items():
        if v is None:
            continue
        typed = {"boolValue": v} if isinstance(v, bool) else {"intValue": str(v)} if isinstance(v, int) else \
            {"doubleValue": v} if isinstance(v, float) else {"stringValue": str(v)}
        out.append({"key": key, "value": typed})
    return out


def _spans(t: dict, content: bool) -> list[dict]:
    trace_id, root = _hex(t["id"], 32), _hex(f"{t['id']}:root", 16)
    failed = t["status"] in ("error", "timeout")
    spans = [{
        "traceId": trace_id, "spanId": root, "name": "invoke_agent hotel_front_desk", "kind": 2,
        "startTimeUnixNano": _nano(t["started_at"]), "endTimeUnixNano": _nano(t["started_at"], t["duration_ms"] or 0),
        "attributes": _attributes({
            "gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "hotel_front_desk", "gen_ai.request.model": t["model"],
            "gen_ai.usage.input_tokens": t["tokens"]["input_tokens"], "gen_ai.usage.output_tokens": t["tokens"]["output_tokens"],
            "hotel.architecture": t["architecture"], "hotel.intent": t["intent"], "hotel.intent_source": t["intent_source"],
            "hotel.language": t["language"], "hotel.channel": t["channel"], "hotel.status": t["status"],
            "hotel.served_from": t.get("served_from"), "gen_ai.server.time_to_first_token_ms": t.get("first_token_ms"),
            **({"input.value": t["user_input"], "output.value": t["final_answer"]} if content else {})}),
        "status": {"code": 2, "message": t["error"] or t["status"]} if failed else {"code": 1}}]
    # a model or tool call belongs to the workflow node that was running when it started
    nodes = [s for s in t["steps"] if s["type"] == "node"]
    for s in t["steps"]:
        parent = root
        if s["type"] != "node":
            running = [n for n in nodes if n["name"] == s["node"] and n["started_at"] <= s["started_at"]]
            parent = _hex(f"{t['id']}:{running[-1]['id']}", 16) if running else root
        name, attributes = {
            "node": (s["name"], {"hotel.node": s["name"]}),
            "model_call": (f"chat {s['name']}", {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "ollama", "gen_ai.request.model": s["name"],
                                                 "gen_ai.usage.input_tokens": (s["tokens"] or {}).get("input_tokens"),
                                                 "gen_ai.usage.output_tokens": (s["tokens"] or {}).get("output_tokens")}),
            "tool_call": (f"execute_tool {s['name']}", {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": s["name"],
                                                        **({"gen_ai.tool.call.arguments": json.dumps(s["input"], ensure_ascii=False),
                                                            "gen_ai.tool.call.result": json.dumps(s["output"], ensure_ascii=False)} if content else {})}),
        }[s["type"]]
        spans.append({"traceId": trace_id, "spanId": _hex(f"{t['id']}:{s['id']}", 16), "parentSpanId": parent, "name": name,
                      "kind": 3 if s["type"] == "model_call" else 1, "startTimeUnixNano": _nano(s["started_at"]),
                      "endTimeUnixNano": _nano(s["started_at"], s["duration_ms"] or 0), "attributes": _attributes(attributes),
                      "status": {"code": 2, "message": (s["error"] or "")[:200] if content else "error"} if s["status"] == "error" else {"code": 1}})
    return spans


def to_otlp(store: PersistentTraceStore, since: datetime, content: bool, version: str) -> dict:
    spans = [span for r in store.rows(since) for span in _spans(json.loads(r["data"]), content)]
    return {"resourceSpans": [{
        "resource": {"attributes": _attributes({"service.name": "hotel-agent-lab", "service.version": version})},
        "scopeSpans": [{"scope": {"name": "app.agent.runner", "version": version}, "spans": spans}]}]}
