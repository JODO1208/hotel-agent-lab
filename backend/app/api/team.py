"""Team endpoints (Version 6.1): staff work through the requests created by the AI front desk.

Security note: there is no login yet – the acting staff member is a request field (`staff_id`), like the
simulated guest room. Like the AI Lab, these endpoints are therefore only mounted in development
(`TEAM_API_ENABLED` / `APP_ENV`). A real deployment needs staff authentication and roles.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import team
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


@router.get("/lobby")
def lobby(conn: Db):
    """Guests waiting at the front desk, with whether their room is clean yet."""
    from app.hotel import simulation

    return simulation.lobby(conn)


@router.post("/lobby/{booking_id}/check-in")
def check_in(conn: Db, booking_id: RequestId, body: Actor):
    return _run(team.check_in_guest, conn, booking_id, body.staff_id)
