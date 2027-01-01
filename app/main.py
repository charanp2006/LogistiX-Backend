from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app import database
from app.core.config import settings
from app.operations import router

app = FastAPI(title="LogistiX", version="0.2.0")
app.include_router(router)


class Liveness(BaseModel):
    status: Literal["alive"] = "alive"


class Readiness(BaseModel):
    database: Literal["connected", "unavailable", "unconfigured"]


@app.get("/health/live", operation_id="liveness")
def liveness() -> Liveness:
    return Liveness()


@app.get(
    "/health/ready", operation_id="readiness", responses={503: {"model": Readiness}}
)
def readiness(response: Response) -> Readiness:
    if settings.database_url and database.reachable():
        return Readiness(database="connected")
    response.status_code = 503
    return Readiness(
        database="unavailable" if settings.database_url else "unconfigured"
    )
