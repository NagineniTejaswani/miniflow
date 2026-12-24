from pathlib import Path

from fastapi import HTTPException, Request

from ..parser import WorkflowError, parse_workflow
from ..workspace import create_run_workspace, new_run_id


def parse_or_422(text: str):
    try:
        return parse_workflow(text)
    except WorkflowError as e:
        raise HTTPException(422, detail={"errors": [str(e)]})


def begin_run(request: Request, store, yaml_text: str, max_concurrency: int,
              inputs: dict[str, bytes]) -> str:
    """Create the run, its folders and database rows, then launch the engine.
    The caller gets the run ID back at once; the UI can open the run page immediately."""
    app = request.app
    workflow = parse_or_422(yaml_text)

    with app.state.start_lock:                      # no two requests slip past the cap together
        if store.count_active_runs() >= app.state.max_active_runs:
            raise HTTPException(
                429, f"{app.state.max_active_runs} runs are already active. "
                     "Wait for one to finish or cancel it.")

        run_id = new_run_id()
        _, workspace = create_run_workspace(app.state.runs_dir, None, run_id)
        inputs_dir = Path(app.state.runs_dir).resolve() / run_id / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        for name, data in inputs.items():
            target = inputs_dir / name
            if target.resolve().parent != inputs_dir.resolve():     # belt and braces
                raise HTTPException(422, f"Bad input name: {name}")
            target.write_bytes(data)
            (workspace / name).write_bytes(data)

        store.create_run(run_id, workflow.name, yaml_text, str(workspace),
                         list(workflow.jobs), max_concurrency)
        try:
            app.state.launcher.start(run_id)
        except Exception as e:                      # could not start the engine process
            store.jobs_cancelled(run_id, list(workflow.jobs))
            store.run_finished(run_id, "FAILED")
            raise HTTPException(500, f"Could not start the engine: {e}")
    return run_id