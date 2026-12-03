import threading
from pathlib import Path

from .storage import StateStore


def watch_for_cancel(db_path, run_id: str, scheduler, stop: threading.Event,
                     interval: float = 0.3) -> threading.Thread:
    """Poll SQLite for a cancel request made by `miniflow cancel` in another process.
    Uses its OWN connection: SQLite connections must not be shared between threads."""
    def loop() -> None:
        store = StateStore(Path(db_path))
        try:
            while not stop.wait(interval):
                if store.is_cancel_requested(run_id):
                    scheduler.cancel()
                    return
        finally:
            store.close()

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread