import threading
import time
from pathlib import Path

from .storage import StateStore
import sqlite3

def watch_for_cancel(db_path, run_id: str, scheduler, stop: threading.Event,
                     interval: float = 0.3, beat_every: float = 2.0) -> threading.Thread:
    """Background thread with its OWN SQLite connection. Two jobs:
    1. heartbeat: tell `recover` this engine is alive
    2. turn a `miniflow cancel` flag in the database into scheduler.cancel()"""
    def loop() -> None:
        store = StateStore(Path(db_path))
        cancelled = False
        last_beat = float("-inf")
        try:
            while not stop.wait(interval):
                try:
                    if time.monotonic() - last_beat >= beat_every:
                        store.heartbeat(run_id)
                        last_beat = time.monotonic()
                    if not cancelled and store.is_cancel_requested(run_id):
                        scheduler.cancel()
                        cancelled = True
                except sqlite3.Error:
                    pass  
        finally:
            store.close()

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread