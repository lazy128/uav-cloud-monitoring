"""FastAPI entrypoint for the UAV Monitoring Backend API."""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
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


app = FastAPI(title="UAV Monitoring Cloud Backend", version="2.0.0", lifespan=lifespan)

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
