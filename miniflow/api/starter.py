from pathlib import Path

from fastapi import HTTPException, Request

from ..inputs import (Provided, load_previous, materialize_inputs, merge_previous,
                      resolve_inputs)
from ..parser import WorkflowError, parse_workflow
from ..workspace import create_run_workspace, new_run_id


def parse_or_422(text: str):
    try:
        return parse_workflow(text)
    except WorkflowError as e:
        raise HTTPException(422, detail={"errors": [str(e)]})


def to_provided(body) -> tuple[dict[str, Provided], list[tuple[str, str]]]:
    values = {pid: Provided([(f.name, f.content) for f in v.files], v.text)
              for pid, v in body.values.items()}
    extras = [(f.name, f.content) for f in body.inputs]
    return values, extras


def begin_run(request: Request, store, yaml_text: str, max_concurrency: int,
              values: dict[str, Provided] | None = None,
              extras: list[tuple[str, str]] | None = None,
              reuse_from: str | None = None) -> str:
    """The single entry for Run, Re-run and 'start with reuse'.
    Order matters: parse, reuse, GATE, and only then take a slot and create anything."""
    app = request.app
    workflow = parse_or_422(yaml_text)
    runs_dir = Path(app.state.runs_dir).resolve()
    values, extras = values or {}, extras or []

    if reuse_from:
        if store.get_run(reuse_from) is None:
            raise HTTPException(404, f"Unknown run: {reuse_from}")
        prev_values, prev_extras = load_previous(runs_dir / reuse_from)
        values, extras = merge_previous(workflow.inputs, prev_values, prev_extras, values, extras)

    resolved, problems = resolve_inputs(workflow.inputs, values, extras)
    if problems:                                  # nothing created, no slot used
        raise HTTPException(422, detail={"errors": problems})

    with app.state.start_lock:                    # no two requests slip past the cap together
        if store.count_active_runs() >= app.state.max_active_runs:
            raise HTTPException(
                429, f"{app.state.max_active_runs} runs are already active. "
                     "Wait for one to finish or cancel it.")

        run_id = new_run_id()
        _, workspace = create_run_workspace(app.state.runs_dir, None, run_id)
        materialize_inputs(runs_dir / run_id, workspace, resolved)

        store.create_run(run_id, workflow.name, yaml_text, str(workspace),
                         list(workflow.jobs), max_concurrency)
        try:
            app.state.launcher.start(run_id)
        except Exception as e:                    # could not start the engine process
            store.jobs_cancelled(run_id, list(workflow.jobs))
            store.run_finished(run_id, "FAILED")
            raise HTTPException(500, f"Could not start the engine: {e}")
    return run_id