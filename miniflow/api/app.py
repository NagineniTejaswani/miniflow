import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import router

FRONTEND_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(runs_dir: str | None = None) -> FastAPI:
    """Factory, so tests can build an app that points at a temporary folder."""
    app = FastAPI(title="MiniFlow API", version="0.1.0")
    app.state.runs_dir = runs_dir or os.environ.get("MINIFLOW_RUNS_DIR", "runs")
    app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS,
                       allow_methods=["GET", "POST"], allow_headers=["*"])
    app.include_router(router)
    return app


app = create_app()          # what uvicorn loads