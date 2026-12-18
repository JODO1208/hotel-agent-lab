"""Fire alarm drill API (Version 8.1).

Two views on the same alarm:
- the team (`/api/team/emergency`): full head count, tasks, controls (start, fire out, all-clear);
- one guest (`/api/emergency?room=…`): only their OWN escape route and status – never other guests' names or
  rooms. Who may see what is decided here, in code, not by the agent.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import emergency, staff_sim

team_router = APIRouter(prefix="/team/emergency", tags=["team"])
guest_router = APIRouter(prefix="/emergency", tags=["emergency"])

Room = Annotated[str, Query(pattern=r"^[0-9]{3}$")]


class StartBody(BaseModel):
    location: str = Field(min_length=3, max_length=20, pattern=r"^([0-9]{3}|Küche|Restaurant|Wäscherei|Rezeption|Werkstatt)$")


class Actor(BaseModel):
    staff_id: int = Field(ge=1)


class AllClearBody(Actor):
    accept_missing: bool = False  # people still missing: the desk confirms it has told the fire brigade


class GuestBody(BaseModel):
    room_number: str = Field(pattern=r"^[0-9]{3}$")


def _run(action, *args):
    try:
        return action(*args)
    except emergency.EmergencyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@team_router.get("")
def team_state(conn: Db):
    """The running alarm (or the last one) with everyone's status, plus the places a drill can start at."""
    places = list(emergency.PLACES) + [r[0] for r in conn.execute(
        "SELECT number FROM rooms WHERE status = 'in_service' ORDER BY number")]
    return {"current": emergency.state(conn), "last": emergency.last(conn), "places": places}


@team_router.post("")
def start(conn: Db, body: StartBody):
    result = _run(emergency.start, conn, body.location)
    staff_sim._say(conn, f"FEUERALARM (Übung): {result['label']} – {result['count']['total']} Personen benachrichtigt")
    return result


@team_router.post("/extinguish")
def extinguish(conn: Db):
    result = _run(emergency.extinguish, conn)
    staff_sim._say(conn, "Feuerwehr: Feuer gelöscht (Übung) – Entwarnung durch die Rezeption möglich")
    return result


@team_router.post("/all-clear")
def all_clear(conn: Db, body: AllClearBody):
    from app.hotel.repository import NotFoundError

    try:
        result = _run(emergency.all_clear, conn, body.staff_id, body.accept_missing)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    staff_sim._say(conn, "Entwarnung (Übung): alle zurück auf die Zimmer, die Arbeit geht weiter")
    return result


@team_router.post("/people/{person_id}/assembled")
def person_assembled(conn: Db, person_id: Annotated[int, Path(ge=1)]):
    return _run(emergency.report_assembled, conn, person_id)


@guest_router.get("")
def guest_view(conn: Db, room: Room | None = None,
               lang: Annotated[Literal["de", "en", "fr", "es", "it"] | None, Query()] = None):
    return emergency.for_room(conn, room, lang)


@guest_router.post("/assembled")
def guest_assembled(conn: Db, body: GuestBody):
    return _run(emergency.guest_assembled, conn, body.room_number)
