import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .launcher import Launcher, SubprocessLauncher
from .routes import router

FRONTEND_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(runs_dir: str | None = None, launcher: Launcher | None = None,
               max_active_runs: int = 3) -> FastAPI:
    app = FastAPI(title="MiniFlow API", version="0.2.0")
    app.state.runs_dir = runs_dir or os.environ.get("MINIFLOW_RUNS_DIR", "runs")
    app.state.launcher = launcher or SubprocessLauncher(app.state.runs_dir)
    app.state.max_active_runs = max_active_runs
    app.state.start_lock = threading.Lock()
    app.state.recovering = {}
    app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS,
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["*"])
    app.include_router(router)
    return app


app = create_app()