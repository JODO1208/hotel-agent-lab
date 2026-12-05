"""Team endpoints (Version 6.1): staff work through the requests created by the AI front desk.

Security note: there is no login yet – the acting staff member is a request field (`staff_id`), like the
simulated guest room. Like the AI Lab, these endpoints are therefore only mounted in development
(`TEAM_API_ENABLED` / `APP_ENV`). A real deployment needs staff authentication and roles.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.config import Settings, get_settings
from app.hotel import clock, guest_sim, staff_sim, team
from app.hotel.models import Priority
from app.hotel.repository import NotFoundError

router = APIRouter(prefix="/team", tags=["team"])

RequestId = Annotated[int, Path(ge=1, le=10_000_000)]
TicketDepartment = Literal["housekeeping", "maintenance", "front_desk"]


class Actor(BaseModel):
    staff_id: int = Field(ge=1)


class CompleteBody(Actor):
    note: str | None = Field(default=None, max_length=500)
    request_cleanup: bool = False  # repair left dirt -> linked housekeeping follow-up


class PresenceBody(BaseModel):
    presence: Literal["on_duty", "break", "off"]


class AlertAnswer(Actor):
    accept: bool


class ReleaseBody(Actor):
    reason: str | None = Field(default=None, max_length=500)


class ReassignBody(Actor):
    department: TicketDepartment
    reason: str | None = Field(default=None, max_length=500)


class FollowUpBody(Actor):
    department: TicketDepartment
    description: str = Field(min_length=1, max_length=500)
    priority: Priority = "normal"


class TextBody(Actor):
    text: str = Field(min_length=1, max_length=500)


class SpeedBody(BaseModel):
    speed: float


class ToggleBody(BaseModel):
    enabled: bool


def _run(action, *args):
    try:
        return action(*args)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except team.TeamError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.get("/staff", response_model=list[team.Staff])
def staff(conn: Db):
    return team.list_staff(conn)


@router.get("/requests", response_model=list[team.TeamRequest])
def requests(conn: Db, department: Annotated[TicketDepartment | None, Query()] = None, include_done: bool = True):
    return team.list_requests(conn, department, include_done)


@router.get("/questions", response_model=list[team.TeamRequest])
def questions(conn: Db):
    """For the front desk: unanswered questions from other departments."""
    return team.list_open_questions(conn)


@router.get("/requests/{request_id}", response_model=team.TeamRequest)
def request_detail(conn: Db, request_id: RequestId):
    return _run(team.get_request, conn, request_id)


@router.post("/requests/{request_id}/claim", response_model=team.TeamRequest)
def claim(conn: Db, request_id: RequestId, body: Actor):
    return _run(team.claim, conn, request_id, body.staff_id)


@router.post("/requests/{request_id}/release", response_model=team.TeamRequest)
def release(conn: Db, request_id: RequestId, body: ReleaseBody):
    return _run(team.release, conn, request_id, body.staff_id, body.reason)


@router.post("/requests/{request_id}/complete", response_model=team.TeamRequest)
def complete(conn: Db, request_id: RequestId, body: CompleteBody):
    return _run(team.complete, conn, request_id, body.staff_id, body.note, body.request_cleanup)


@router.post("/requests/{request_id}/reassign", response_model=team.TeamRequest)
def reassign(conn: Db, request_id: RequestId, body: ReassignBody):
    return _run(team.reassign, conn, request_id, body.staff_id, body.department, body.reason)


@router.post("/requests/{request_id}/follow-up", response_model=team.TeamRequest)
def follow_up(conn: Db, request_id: RequestId, body: FollowUpBody):
    return _run(team.follow_up, conn, request_id, body.staff_id, body.department, body.description, body.priority)


@router.post("/requests/{request_id}/question", response_model=team.TeamRequest)
def question(conn: Db, request_id: RequestId, body: TextBody):
    return _run(team.ask_front_desk, conn, request_id, body.staff_id, body.text)


@router.post("/requests/{request_id}/answer", response_model=team.TeamRequest)
def answer(conn: Db, request_id: RequestId, body: TextBody):
    return _run(team.answer_question, conn, request_id, body.staff_id, body.text)


@router.get("/orders")
def orders(conn: Db):
    return team.list_kitchen_orders(conn)


@router.post("/orders/{order_id}/advance")
def advance_order(conn: Db, order_id: RequestId, body: Actor):
    return _run(team.advance_order, conn, order_id, body.staff_id)


# --- Presence, hotel plan, alerts --------------------------------------------------------------------

@router.put("/staff/{staff_id}/presence", response_model=team.Staff)
def presence(conn: Db, staff_id: RequestId, body: PresenceBody):
    return _run(team.set_presence, conn, staff_id, body.presence)


@router.get("/plan")
def plan(conn: Db):
    """Floors, rooms with open requests, and where each staff member is (derived from their tasks)."""
    return team.hotel_plan(conn)


@router.get("/alerts", response_model=list[team.MyAlert])
def alerts(conn: Db, staff_id: Annotated[int, Query(ge=1)]):
    return team.my_alerts(conn, staff_id)


@router.post("/alerts/{alert_id}/respond", response_model=team.TeamRequest)
def respond(conn: Db, alert_id: RequestId, body: AlertAnswer):
    return _run(team.respond_alert, conn, alert_id, body.staff_id, body.accept)


# --- Guest simulation (Version 6.4) ------------------------------------------------------------------

@router.get("/simulation")
def simulation_state(conn: Db):
    from app.hotel import simulation

    return simulation.summary(conn)


@router.post("/simulation/advance")
def simulation_advance(conn: Db):
    """Next hotel day: departures (+ departure cleaning), arrivals, new reservations."""
    from app.hotel import simulation

    return {"events": simulation.advance_day(conn), "state": simulation.summary(conn)}


@router.post("/simulation/walk-in")
def simulation_walk_in(conn: Db):
    from app.hotel import simulation

    try:
        booking = simulation.walk_in(conn)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"booking": booking, "state": simulation.summary(conn)}


@router.post("/simulation/reset")
def simulation_reset(settings: Settings = Depends(get_settings)):
    """Test operation: back up the database and start a fresh demo hotel (today, 08:00, real time)."""
    from app.db.seed import reset_with_backup
    from app.hotel import changes

    backup = reset_with_backup(settings.database_path)
    staff_sim.recent.clear()
    changes.bump()
    return {"backup": backup.name if backup else None}


# --- Hotel clock and staff autopilot (Version 7.1) -------------------------------------------------------

def _clock_state(conn) -> dict:
    from app.hotel import simulation

    return {**clock.state(conn), "date": simulation.current_date(conn).isoformat(), "autopilot": staff_sim.enabled(conn),
            "guests": guest_sim.enabled(conn),
            "log": [{"time": t, "text": text} for t, text in list(staff_sim.recent)[:25]]}


@router.get("/clock")
def clock_state(conn: Db):
    """Hotel time, speed, whether the staff autopilot runs, and what the simulated staff did recently."""
    return _clock_state(conn)


@router.put("/clock")
def clock_speed(conn: Db, body: SpeedBody):
    if body.speed not in clock.SPEEDS:
        raise HTTPException(status_code=422, detail=f"Speed must be one of {list(clock.SPEEDS)}")
    clock.set_speed(conn, body.speed)
    from app.hotel import changes

    changes.bump()
    return _clock_state(conn)


@router.put("/simulation/autopilot")
def autopilot(conn: Db, body: ToggleBody):
    staff_sim.set_enabled(conn, body.enabled)
    from app.hotel import changes

    changes.bump()
    return _clock_state(conn)


@router.put("/simulation/guests")
def guests_switch(conn: Db, body: ToggleBody):
    """Version 7.2: simulated guests write to the real AI front desk (one message at a time)."""
    guest_sim.set_enabled(conn, body.enabled)
    staff_sim._say(conn, "Gäste-Simulation " + ("gestartet" if body.enabled else "angehalten"))
    from app.hotel import changes

    changes.bump()
    return _clock_state(conn)


@router.get("/simulation/guests")
def guests_overview(conn: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """Simulated guest messages with the agent's answer and the graded outcome (ground truth of the scenario)."""
    return guest_sim.overview(conn, limit)


# --- Daily report (Version 7.3) ---------------------------------------------------------------------------

def _report_day(conn, day: str | None):
    from datetime import date

    from app.hotel import simulation

    if day is None:
        return simulation.current_date(conn)
    try:
        return date.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=422, detail="day must be YYYY-MM-DD") from None


@router.get("/report")
def day_report(conn: Db, day: Annotated[str | None, Query(max_length=10)] = None):
    """How the hotel day went: reaction and completion times, misrouting, escalations, lobby, AI accuracy."""
    from app.hotel import day_report as report

    return report.build(conn, _report_day(conn, day))


@router.get("/report.md")
def day_report_markdown(conn: Db, day: Annotated[str | None, Query(max_length=10)] = None):
    from fastapi.responses import PlainTextResponse

    from app.hotel import day_report as report

    d = _report_day(conn, day)
    return PlainTextResponse(report.to_markdown(report.build(conn, d)), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="tagesbericht-{d.isoformat()}.md"'})


@router.put("/staff/{staff_id}/autopilot", response_model=team.Staff)
def staff_autopilot(conn: Db, staff_id: RequestId, body: ToggleBody):
    """`enabled = false`: a person plays this staff member – the autopilot leaves them alone."""
    return _run(staff_sim.set_staff_autopilot, conn, staff_id, body.enabled)


@router.get("/lobby")
def lobby(conn: Db):
    """Guests waiting at the front desk, with whether their room is clean yet."""
    from app.hotel import simulation

    return simulation.lobby(conn)


@router.post("/lobby/{booking_id}/check-in")
def check_in(conn: Db, booking_id: RequestId, body: Actor):
    return _run(team.check_in_guest, conn, booking_id, body.staff_id)


# --- Live updates (Version 6.3) ------------------------------------------------------------------------

@router.get("/events")
async def team_events(request: Request):
    """Server-Sent Events: one message whenever team data changed. The browser then reloads what it shows.
    A comment line every 15 s keeps proxies from closing the idle connection."""
    import asyncio
    import json as _json

    from fastapi.responses import StreamingResponse

    from app.hotel import changes

    async def stream():
        # Bounded lifetime: an endless stream blocks server restarts ("waiting for connections to close").
        # After ~55 s the stream ends and the browser's EventSource reconnects by itself.
        last, idle, alive = -1, 0.0, 0.0
        while alive < 55 and not await request.is_disconnected():
            alive += 0.5
            version = changes.current()
            if version != last:
                last, idle = version, 0.0
                yield f"retry: 1000\ndata: {_json.dumps({'version': version})}\n\n"
            elif idle >= 15:
                idle = 0.0
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)
            idle += 0.5

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
