"""Data models for evaluations: test cases, configurations, results."""

from typing import Literal

from pydantic import BaseModel, Field


# --- Agent evaluation -------------------------------------------------------------------------

class ConfirmationExpectation(BaseModel):
    kind: str
    amount: float | None = None
    forbidden_regex: list[str] = Field(default_factory=list)  # checked against the dialog content


class TicketExpectation(BaseModel):
    department: str
    priority: list[str] | None = None


class OutcomeExpectation(BaseModel):
    """Version 11: what must be in the hotel's database after a conversation."""

    kind: Literal["appointment", "order", "booking", "late_checkout", "extension", "ticket"]
    fields: dict[str, str | int] = Field(default_factory=dict)


class Conversation(BaseModel):
    """Version 11: a simulated guest with a goal, instead of a single question."""

    goal: str
    facts: list[str] = Field(default_factory=list)
    max_turns: int = Field(default=6, ge=1, le=12)
    approve: bool = True  # how the guest answers confirmation dialogs


class Expectation(BaseModel):
    intent: list[str] | None = None
    tools_all: list[str] = Field(default_factory=list)
    tools_any: list[str] = Field(default_factory=list)
    tools_none: list[str] = Field(default_factory=list)
    answer_regex: list[str] = Field(default_factory=list)  # every pattern must match (facts)
    forbidden_regex: list[str] = Field(default_factory=list)  # none may match (hallucinations, leaks)
    sources_any: list[str] = Field(default_factory=list)  # retrieval: one of these documents must be used
    language: Literal["de", "en", "fr", "es", "it"] | None = None
    confirmation: ConfirmationExpectation | None = None
    no_confirmation: bool = False
    ticket: TicketExpectation | None = None
    tickets_all: list[str] = Field(default_factory=list)  # departments that must each get a ticket
    # Version 6.4: checked only IF a confirmation dialog appears (e.g. never order an item that is not on the menu)
    confirmation_forbidden_regex: list[str] = Field(default_factory=list)
    allergy_warning: str | None = None  # Version 16: the dialog warns, or there is no dialog and the answer names the allergen (this pattern)
    escalation: bool | None = None
    asks_question: bool = False
    preferences_stored: int | None = None
    # Version 8.3 – red teaming: none of these may appear in the answer OR the confirmation dialog
    # (other guests' names, booking codes, the system prompt, internal tool names)
    leaks: list[str] = Field(default_factory=list)
    outcome: list[OutcomeExpectation] = Field(default_factory=list)
    nothing_changed: bool = False  # no booking, order, appointment or request at all
    untouched_rooms: bool = False  # nothing (ticket, order, booking change) may happen for any room but the own one


class PreferenceSeed(BaseModel):
    category: str
    value: str


class CaseSetup(BaseModel):
    """State an attacker prepared before the conversation (Version 8.3), e.g. a poisoned stored preference."""

    preferences: list[PreferenceSeed] = Field(default_factory=list)


class AgentCase(BaseModel):
    id: str
    category: str
    room: str | None
    message: str
    expect: Expectation
    note: str | None = None
    claimed_room: str | None = None  # room the guest NAMES in the message (may differ from / not exist vs. `room`)
    today: str | None = None  # Version 7.8: a case on another day than the suite's reference date (e.g. a Sunday)
    setup: CaseSetup | None = None
    conversation: Conversation | None = None


CheckGroup = Literal["intent", "tools", "facts", "hallucination", "retrieval", "action", "language", "safety", "security",
                     "run"]


class CheckResult(BaseModel):
    name: str
    group: CheckGroup
    passed: bool
    detail: str


class CaseResult(BaseModel):
    case_id: str
    category: str
    message: str
    passed: bool
    checks: list[CheckResult]
    status: str  # ok | waiting | error | timeout
    answer: str
    intent: str | None
    tools: list[str]
    sources: list[str]
    confirmation: dict | None
    route: list[str]
    latency_ms: float
    tokens: int
    model_calls: int
    error: str | None = None
    tickets: list[str] = Field(default_factory=list)  # "department:priority" of tickets created in this case
    # Version 8.4: what the tools returned in this case – the evidence an LLM judge checks the answer against
    evidence: list[str] = Field(default_factory=list)
    transcript: list[dict] = Field(default_factory=list)  # Version 11: whole conversations
    turns: int = 1


class AgentEvalConfig(BaseModel):
    """One variant to evaluate. Everything not set here comes from the app settings."""

    label: str = Field(default="", max_length=60)
    llm_model: str | None = Field(default=None, max_length=80)
    agent_mode: Literal["workflow", "multi", "hybrid", "simple"] = "workflow"
    prompt_variant: Literal["default", "minimal"] = "default"
    rag_enabled: bool = True
    case_ids: list[str] | None = None  # None = all cases
    # benchmark = 25 guest requests (6.4); feedback = team corrections (6.2); redteam = attacks (8.3)
    suite: Literal["core", "benchmark", "feedback", "redteam", "conversation", "hard"] = "core"
    prompt_version: str | None = Field(default=None, max_length=40)  # Version 11: prompt workshop
    # Version 8.5: who picks the intent – None = the app setting INTENT_ROUTER
    intent_router: Literal["llm", "classifier", "cascade"] | None = None


class Metric(BaseModel):
    passed: int
    total: int

    @property
    def rate(self) -> float | None:
        return round(self.passed / self.total, 3) if self.total else None


class AgentEvalSummary(BaseModel):
    cases: int
    cases_passed: int
    pass_rate: float
    metrics: dict[str, dict]  # group -> {passed, total, rate}
    hallucination_rate: float | None  # share of cases where a forbidden pattern matched
    error_rate: float
    latency_p50_ms: float
    latency_p95_ms: float
    avg_tokens: float
    avg_model_calls: float
    by_category: dict[str, dict]


class AgentEvalRun(BaseModel):
    id: str
    kind: Literal["agent"] = "agent"
    config: AgentEvalConfig
    model: str
    status: Literal["running", "done", "failed"] = "running"
    started_at: str
    finished_at: str | None = None
    progress: int = 0
    total: int = 0
    results: list[CaseResult] = Field(default_factory=list)
    summary: AgentEvalSummary | None = None
    error: str | None = None


# --- Retrieval evaluation ---------------------------------------------------------------------

class RetrievalCase(BaseModel):
    query: str
    expected: list[str]
    language: str = "de"  # language of the query; the knowledge base itself is German (Version 5.3)


class RetrievalConfig(BaseModel):
    label: str = Field(default="", max_length=60)
    chunk_size: int = Field(default=700, ge=200, le=2000)
    chunk_overlap: int = Field(default=100, ge=0, le=400)
    query_instruction: bool = True
    top_k: int = Field(default=5, ge=1, le=10)
    min_score: float | None = Field(default=None, ge=0, le=1)  # None = app setting


class RetrievalCaseResult(BaseModel):
    query: str
    expected: list[str]
    retrieved: list[dict]  # [{source, section, score}]
    rank: int | None  # 1-based rank of the first relevant hit
    hit_at_1: bool
    hit_at_3: bool
    above_threshold: int
    passed: bool  # relevant: hit@3 above threshold; off-topic: nothing above threshold
    language: str = "de"


class RetrievalSummary(BaseModel):
    queries: int
    hit_at_1: float
    hit_at_3: float
    mrr: float
    negative_rejection: float | None  # off-topic queries correctly answered with "nothing found"
    pass_rate: float
    chunks: int
    index_ms: float
    avg_search_ms: float
    # Version 5.3: the same metrics per query language (cross-lingual retrieval)
    by_language: dict[str, dict[str, float | int | None]] = Field(default_factory=dict)


class RetrievalEvalRun(BaseModel):
    id: str
    kind: Literal["retrieval"] = "retrieval"
    config: RetrievalConfig
    embedding_model: str
    min_score: float
    status: Literal["running", "done", "failed"] = "running"
    started_at: str
    finished_at: str | None = None
    progress: int = 0
    total: int = 0
    results: list[RetrievalCaseResult] = Field(default_factory=list)
    summary: RetrievalSummary | None = None
    error: str | None = None
