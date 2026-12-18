"""Evaluation results as JSON files in data/runtime/evals (git-ignored, local only)."""

import json
import re
from pathlib import Path

from pydantic import TypeAdapter

from app.evals.models import AgentEvalRun, RetrievalEvalRun

RunType = AgentEvalRun | RetrievalEvalRun
_ADAPTER = TypeAdapter(RunType)
_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[a-f0-9]{4}$")


class EvalStore:
    def __init__(self, directory: Path):
        self.dir = directory
        self.live: dict[str, RunType] = {}  # runs in progress

    def _path(self, run_id: str) -> Path:
        if not _ID.match(run_id):  # ids become file names – never trust them unchecked
            raise ValueError("invalid run id")
        return self.dir / f"{run_id}.json"

    def save(self, run: RunType) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._path(run.id).write_text(run.model_dump_json(indent=1), encoding="utf-8")

    def get(self, run_id: str) -> RunType | None:
        if run_id in self.live:
            return self.live[run_id]
        path = self._path(run_id)
        return _ADAPTER.validate_json(path.read_text(encoding="utf-8")) if path.exists() else None

    def delete(self, run_id: str) -> bool:
        path = self._path(run_id)
        if path.exists():
            path.unlink()
            return True
        return False

    def list(self) -> list[dict]:
        """Compact overview (without per-case results), newest first."""
        runs: dict[str, dict] = {}
        if self.dir.exists():
            for path in self.dir.glob("*.json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict) or "id" not in data or "kind" not in data:
                    continue  # other files in the folder (e.g. feedback_cases.json, Version 6.2) are not runs
                runs[data["id"]] = data
        for run in self.live.values():
            runs[run.id] = json.loads(run.model_dump_json())
        overview = []
        for data in runs.values():
            overview.append({k: data.get(k) for k in (
                "id", "kind", "config", "model", "embedding_model", "status", "started_at", "finished_at",
                "progress", "total", "summary", "error", "min_score")})
        return sorted(overview, key=lambda r: r["id"], reverse=True)
