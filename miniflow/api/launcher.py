import os
import subprocess
import sys
from pathlib import Path
from typing import Protocol


class Launcher(Protocol):
    """How the API starts engine processes. Tests replace this with a fake."""
    def start(self, run_id: str) -> None: ...
    def recover(self, run_id: str) -> None: ...


class SubprocessLauncher:
    def __init__(self, runs_dir: str) -> None:
        self.runs_dir = str(Path(runs_dir).resolve())

    def start(self, run_id: str) -> None:
        self._spawn(["execute", run_id], run_id, "engine.log")

    def recover(self, run_id: str) -> None:
        self._spawn(["recover", run_id], run_id, "recover.log")

    def _spawn(self, args: list[str], run_id: str, log_name: str) -> None:
        folder = Path(self.runs_dir) / run_id
        folder.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "miniflow", *args, "--runs-dir", self.runs_dir]
        if os.name == "nt":                      # own console-less process group (Windows)
            extra = {"creationflags": subprocess.DETACHED_PROCESS
                     | subprocess.CREATE_NEW_PROCESS_GROUP}
        else:                                    # own session (Linux, macOS)
            extra = {"start_new_session": True}
        with open(folder / log_name, "ab") as log:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log,
                             stderr=subprocess.STDOUT, **extra)