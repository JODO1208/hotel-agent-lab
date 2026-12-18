"""Proactive agent API (Version 8.2).

- the team (`/api/team/proactive`): approvals waiting for the front desk, the latest messages with how they were
  written (model or template, and why), today's numbers; approve or reject a room change;
- one guest (`/api/proactive?room=…`): only the hotel's messages to the booking in that room – never internal
  notes, facts or other guests' messages; accept or decline an offer.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import proactive
from app.hotel.repository import NotFoundError

team_router = APIRouter(prefix="/team/proactive", tags=["team"])
guest_router = APIRouter(prefix="/proactive", tags=["proactive"])

Room = Annotated[str, Query(pattern=r"^[0-9]{3}$")]
MessageId = Annotated[int, Path(ge=1)]


class Decision(BaseModel):
    staff_id: int = Field(ge=1)
    approve: bool


class GuestAnswer(BaseModel):
    room_number: str = Field(pattern=r"^[0-9]{3}$")
    accept: bool


def _run(action, *args):
    try:
        return action(*args)
    except proactive.ProactiveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@team_router.get("")
def team_overview(conn: Db):
    return proactive.overview(conn)


@team_router.post("/{message_id}/decide")
def decide(conn: Db, message_id: MessageId, body: Decision):
    return _run(proactive.decide, conn, message_id, body.staff_id, body.approve)


@guest_router.get("")
def guest_messages(conn: Db, room: Room):
    return proactive.for_room(conn, room)


@guest_router.post("/{message_id}/answer")
def guest_answer(conn: Db, message_id: MessageId, body: GuestAnswer):
    result = _run(proactive.answer, conn, message_id, body.room_number, body.accept)
    return {"id": result["id"], "response": result["response"],
            "moved_to": result["facts"].get("new_room") if result["response"] == "accepted" else None}
