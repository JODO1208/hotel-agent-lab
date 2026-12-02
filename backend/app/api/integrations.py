"""AI Lab: status of the external services and switching them between simulated and live (Version 5.4).

Lab-only (not mounted in production): switching to live makes the server call third-party APIs.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel

lab_router = APIRouter(tags=["lab"])


class ModeChange(BaseModel):
    mode: Literal["simulated", "live"]


@lab_router.get("/integrations")
def integrations_status(request: Request) -> list[dict]:
    return request.app.state.integrations.status()


@lab_router.put("/integrations/{name}/mode")
def set_integration_mode(
    request: Request, body: ModeChange, name: Annotated[str, Path(pattern=r"^(weather|currency)$")]
) -> list[dict]:
    services = request.app.state.integrations.all
    if name not in services:
        raise HTTPException(status_code=404, detail="Unknown integration")
    services[name].mode = body.mode
    return request.app.state.integrations.status()
