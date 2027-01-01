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
    roles = {"operator": settings.OPERATOR_TOKEN, "pilot": settings.PILOT_TOKEN,
             "archivist": settings.ARCHIVIST_TOKEN}
    configured = {role: token for role, token in roles.items() if token}
    if not configured and not settings.REQUIRE_OPERATOR:
        return
    if (not configured or len(set(configured.values())) != len(configured)
            or any(len(t.strip()) < 32 or not t.isascii() or not t.isprintable() or " " in t for t in configured.values())):
        raise HTTPException(status_code=503, detail="Operator credentials unavailable")
    supplied = request.headers.get("authorization", "").encode()
    matches = [role for role, token in configured.items()
               if compare_digest(supplied, f"Bearer {token}".encode())]
    if not matches:
        raise HTTPException(status_code=401, detail="Operator token required",
                            headers={"WWW-Authenticate": "Bearer"})
    role = matches[0]
    allowed = {
        "pilot": {"/api/uavs/{uav_id}/command", "/api/swarm/commands"},
        "archivist": {"/api/logs/archive/{uav_id}"},
    }
    route = request.scope["route"].path
    if role != "operator" and route not in allowed[role]:
        raise HTTPException(status_code=403, detail="Insufficient role")
    logging.getLogger("uav.audit").info("write_authorized role=%s route=%s", role, route)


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
