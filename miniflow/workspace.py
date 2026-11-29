import shutil
import uuid
from datetime import datetime
from pathlib import Path


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def create_run_workspace(runs_dir: str, input_path: str | None = None,
                         run_id: str | None = None) -> tuple[str, Path]:
    """Create a fresh workspace for one run. Returns (run_id, workspace_path)."""
    run_id = run_id or new_run_id()
    workspace = Path(runs_dir).resolve() / run_id / "workspace"
    workspace.mkdir(parents=True, exist_ok=False)   # never reuse a run folder

    if input_path:
        src = Path(input_path)
        if src.is_dir():
            shutil.copytree(src, workspace, dirs_exist_ok=True)
        else:
            shutil.copy2(src, workspace / src.name)
    return run_id, workspace