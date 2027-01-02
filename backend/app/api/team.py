"""Team endpoints (Version 6.1): staff work through the requests created by the AI front desk.

Security note: there is no login yet – the acting staff member is a request field (`staff_id`), like the
simulated guest room. Like the AI Lab, these endpoints are therefore only mounted in development
(`TEAM_API_ENABLED` / `APP_ENV`). A real deployment needs staff authentication and roles.
"""

import asyncio
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.config import Settings, get_settings
from app.hotel import changes, clock, dashboard, effect, forecast, guest_sim, handover, journey, kitchen, prices, room_control, roster, satisfaction, shift_plan, staff_sim, stock, team
from app.hotel.models import Priority
from app.hotel.guest_service import ServiceError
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


class ToggleBody(BaseModel):
    enabled: bool


def _run(action, *args):
    try:
        return action(*args)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except (team.TeamError, ServiceError) as exc:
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


@router.get("/orders/promises")
def order_promises(conn: Db):
    """Version 17: were the last deliveries as quick as the guests were told?"""
    return kitchen.record(conn)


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

class FaultBody(BaseModel):
    room: str = Field(pattern=r"^[0-9]{3}$")
    device: Literal["light", "curtain", "heating", "lock"]


@router.post("/simulation/fault", status_code=204)
def break_device(conn: Db, body: FaultBody):
    """Version 12: a device in the room stops working – nobody is told, the house has to notice it itself."""
    _run(lambda: room_control.break_device(conn, body.room, body.device))


@router.get("/simulation")
def simulation_state(conn: Db):
    from app.hotel import simulation

    return simulation.summary(conn)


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
    """Test operation: back up the database and start a fresh demo hotel (today, on the real clock)."""
    from app.db.seed import reset_with_backup
    from app.hotel import changes

    backup = reset_with_backup(settings.database_path)
    from app.main import sync_clock

    sync_clock(settings)  # the fresh hotel starts now, on the real clock – with the simulations on (7.5)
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
    """Hotel time (= real local time), whether staff and guests are simulated, and what happened recently."""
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


@router.put("/simulation/guests/hard")
def hard_guests_switch(conn: Db, body: ToggleBody):
    """Version 13: a third of the simulated guests write with typos, in dialect, with several wishes …"""
    guest_sim.set_hard(conn, body.enabled)
    return guest_sim.overview(conn)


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


@router.get("/arrivals")
def arrivals(conn: Db):
    """Who is still on the way today (Version 12)."""
    return journey.expected(conn)


@router.get("/forecast")
def forecast_of_nights(conn: Db, days: Annotated[int, Query(ge=14, le=90)] = 60):
    """Bookings, expected occupancy and price proposals per night (Version 12)."""
    return forecast.outlook(conn, days)


class PriceBody(BaseModel):
    first: date
    last: date
    factor: float = Field(ge=prices.LOWEST, le=prices.HIGHEST)
    accept: bool = True


@router.put("/prices")
def set_prices(conn: Db, body: PriceBody):
    """The team accepts, declines or sets a price for a range of nights. Nothing changes a price without this call."""
    today = clock.now(conn).date()
    if not today <= body.first <= body.last <= today + timedelta(days=365):
        raise HTTPException(status_code=422, detail="Only future nights, first before last")
    (prices.set_factor if body.accept else prices.decline)(conn, body.first, body.last, body.factor, clock.iso(conn))
    changes.bump()
    return {"ok": True}


@router.post("/lobby/{booking_id}/check-in")
def check_in(conn: Db, booking_id: RequestId, body: Actor):
    return _run(team.check_in_guest, conn, booking_id, body.staff_id)


# --- Live updates (Version 6.3) ------------------------------------------------------------------------

@router.get("/events")
async def team_events(request: Request):
    """Server-Sent Events: one message whenever team data changed. The browser then reloads what it shows.
    A comment line every 15 s keeps proxies from closing the idle connection."""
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


# --- Version 11: management overview, shift plan, handover, preventive maintenance -------------------------------

ClockTime = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class ShiftBody(BaseModel):
    staff_id: int = Field(ge=1)
    day: date
    start: ClockTime | None = None  # both None = day off
    end: ClockTime | None = None
    break_at: ClockTime | None = None


class MaintenanceBody(BaseModel):
    room: str = Field(pattern=r"^[0-9]{3}$")
    device: Literal["Klimaanlage/Heizung", "Abfluss/Sanitär", "Fernseher", "WLAN", "Licht/Elektrik", "Tür/Schloss"]


@router.get("/dashboard")
def overview(conn: Db):
    return dashboard.build(conn)


@router.get("/shifts")
def shift_week(conn: Db, start: date | None = None):
    today = clock.now(conn).date()
    first = start or today
    if abs((first - today).days) > 90:
        raise HTTPException(status_code=422, detail="Nur 90 Tage vor oder nach heute")
    return shift_plan.week(conn, first - timedelta(days=first.weekday()))


@router.put("/shifts", status_code=204)
def set_shift(conn: Db, body: ShiftBody):
    _run(shift_plan.set_shift, conn, body.staff_id, body.day, body.start, body.end, body.break_at)


class MakeUpBody(BaseModel):
    staff_id: int
    gesture: Literal["call", "drink", "late_checkout", "credit"]


@router.get("/guests/mood")
def guest_mood(conn: Db):
    """Version 12: guests with signs of trouble, why, and what could make up for it."""
    return satisfaction.overview(conn)


@router.post("/guests/{booking_id}/make-up")
def make_up(conn: Db, booking_id: int, body: MakeUpBody):
    return _run(satisfaction.make_up, conn, booking_id, body.gesture, body.staff_id)


@router.get("/guests/effect")
def goodwill_effect(conn: Db):
    """Version 13: does an apology work, and what does it cost?"""
    return effect.overview(conn)


@router.put("/guests/effect/trial")
def goodwill_trial(conn: Db, body: ToggleBody):
    effect.set_trial(conn, body.enabled)
    return effect.overview(conn)


class DismissBody(BaseModel):
    staff_id: int
    dismissed: bool = True


@router.post("/guests/signals/{signal_id}/dismiss")
def dismiss_signal(conn: Db, signal_id: int, body: DismissBody):
    """Version 12.15: "not meant that way" – the message no longer counts (or counts again)."""
    return _run(satisfaction.dismiss, conn, signal_id, body.staff_id, body.dismissed)


class SupplyOrderBody(BaseModel):
    code: str = Field(pattern=r"^[a-z_]{2,20}$|^menu:[0-9]{1,6}$")
    quantity: int = Field(ge=1, le=1000)
    staff_id: int | None = None


@router.get("/stock")
def stock_overview(conn: Db):
    """Version 13: what is in the store, how long it lasts, what should be ordered."""
    return stock.overview(conn)


@router.post("/stock/orders")
def order_supply(conn: Db, body: SupplyOrderBody):
    try:
        return _run(stock.order, conn, body.code, body.quantity, body.staff_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


class RosterBody(BaseModel):
    start: date
    cells: list[ShiftBody] = Field(max_length=200)


def _monday(conn, start: date) -> date:
    if abs((start - clock.now(conn).date()).days) > 60:
        raise HTTPException(status_code=422, detail="Nur 60 Tage vor oder nach heute")
    return start - timedelta(days=start.weekday())


@router.get("/roster")
def propose_roster(conn: Db, start: date):
    """Version 12: a roster worked out by a search. Nothing is saved."""
    return _run(roster.propose, conn, _monday(conn, start))


@router.put("/roster", status_code=204)
def adopt_roster(conn: Db, body: RosterBody):
    _run(roster.adopt, conn, _monday(conn, body.start), [c.model_dump() for c in body.cells])


@router.delete("/roster/{start}", status_code=204)
def usual_roster(conn: Db, start: date):
    _run(roster.usual, conn, _monday(conn, start))


@router.delete("/shifts/{staff_id}/{day}", status_code=204)
def reset_shift(conn: Db, staff_id: RequestId, day: date):
    _run(shift_plan.reset_shift, conn, staff_id, day)


@router.get("/handover")
def handovers(conn: Db):
    return handover.latest(conn)


@router.post("/handover", status_code=201)
async def write_handover(request: Request, conn: Db):
    facts = await asyncio.to_thread(handover.facts, conn)
    result = await handover.write(request.app.state.chat_model, facts)
    return await asyncio.to_thread(handover.store, conn, None, facts, result)


@router.post("/maintenance", status_code=201)
def order_maintenance(conn: Db, body: MaintenanceBody):
    return {"request_id": _run(dashboard.order_maintenance, conn, body.room, body.device)}
