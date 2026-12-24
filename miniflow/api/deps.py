from contextlib import contextmanager
from pathlib import Path

from fastapi import Request

from ..storage import StateStore


@contextmanager
def open_store(request: Request):
    """A fresh SQLite connection for this request only, opened and closed on
    the SAME thread. (Connections must not be shared between threads.)"""
    store = StateStore(Path(request.app.state.runs_dir) / "miniflow.db")
    try:
        yield store
    finally:
        store.close()