"""FastAPI entrypoint for the UAV Monitoring Backend API."""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from secrets import compare_digest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from .adapters.inbound.http import routes_health, routes_logs, routes_swarm, routes_uavs
from .bootstrap import build_api_container
from .config.settings import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = build_api_container(settings)
    app.state.container = container
    container.start()
    yield
    container.stop()


async def require_operator(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    token = settings.OPERATOR_TOKEN
    if not token and not settings.REQUIRE_OPERATOR:
        return
    if not token or len(token.strip()) < 32:
        raise HTTPException(status_code=503, detail="Operator credentials unavailable")
    supplied = request.headers.get("authorization", "")
    if not compare_digest(supplied.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, detail="Operator token required",
                            headers={"WWW-Authenticate": "Bearer"})


app = FastAPI(dependencies=[Depends(require_operator)], title="UAV Monitoring Cloud Backend", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_health.router)
app.include_router(routes_uavs.router)
app.include_router(routes_logs.router)
app.include_router(routes_swarm.router)

Instrumentator().instrument(app).expose(app)
