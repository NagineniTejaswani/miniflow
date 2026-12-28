import typer

from .parser import WorkflowError, load_workflow
from .docker_executor import DockerJobExecutor
from .scheduler import Scheduler
from .timeline import format_timeline
app = typer.Typer(help="MiniFlow: a tiny durable workflow engine.")
from pathlib import Path
from .workspace import create_run_workspace
from .storage import StateStore
import signal
import threading

from .cancel import watch_for_cancel
from .models import JobState
from .docker_executor import DockerContainerLookup, DockerJobExecutor
from .parser import WorkflowError, load_workflow, parse_workflow
from .recovery import prepare_recovery
import sqlite3
import re

from .inputs import Provided, materialize_inputs, resolve_inputs

_MAPPED = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)=(.+)$")

@app.callback()
def main() -> None:
    """MiniFlow CLI."""

def _install_sigint(scheduler):
    """First Ctrl+C = graceful cancel. Returns the previous handler to restore."""
    def handler(signum, frame):
        if scheduler.cancel_event.is_set():
            typer.echo("Already cancelling, please wait for containers to stop...")
            return
        typer.echo("\nCancelling... stopping containers.")
        # Run set() in another thread: calling it inside a signal handler could
        # deadlock if the main thread is holding the Event's internal lock.
        threading.Thread(target=scheduler.cancel, daemon=True).start()

    try:
        return signal.signal(signal.SIGINT, handler)
    except ValueError:            # not the main thread (e.g. some test runners)
        return None

@app.command()
def validate(path: str) -> None:
    """Validate a workflow definition."""
    try:
        workflow = load_workflow(path)
    except WorkflowError as e:
        typer.secho(f"✗ Invalid: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    typer.secho(
        f"✓ Valid: '{workflow.name}' ({len(workflow.jobs)} jobs)",
        fg=typer.colors.GREEN,
    )

@app.command()
def status(
    run_id: str = typer.Argument(None, help="Run ID (omit to list recent runs)"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run data lives"),
    job: str = typer.Option(None, "--job", help="Show every attempt of one job"),
) -> None:
    """Show the saved state of a run."""
    store = StateStore(Path(runs_dir) / "miniflow.db")

    if run_id is None:
        runs = store.list_runs()
        if not runs:
            typer.echo("No runs yet.")
            return
        for r in runs:
            typer.echo(f"{r['run_id']}  {r['status']:<8} {r['workflow_name']}")
        return

    run = store.get_run(run_id)
    if run is None:
        typer.secho(f"✗ Unknown run: {run_id}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Run:       {run['run_id']}")
    typer.echo(f"Workflow:  {run['workflow_name']}")
    typer.echo(f"Status:    {run['status']}")
    typer.echo(f"Started:   {run['created_at']}")
    typer.echo(f"Finished:  {run['finished_at'] or '-'}\n")
    typer.echo(f"{'JOB':<12} {'STATE':<9} {'ATTEMPTS':<9} DETAIL")
    for j in store.get_jobs(run_id):
        detail = j["message"] if j["state"] in ("FAILED", "RETRYING") else ""
        typer.echo(f"{j['job_id']:<12} {j['state']:<9} {j['attempts']:<9} {detail}")

    if job:
        typer.echo(f"\nAttempts for {job}:")
        for a in store.get_attempts(run_id, job):
            typer.echo(f"  #{a['attempt_no']} {a['status']:<8} "
                       f"exit={a['exit_code']}  {a['message'] or ''}")

@app.command()
def cancel(
    run_id: str,
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run data lives"),
) -> None:
    """Ask a running workflow to stop."""
    store = StateStore(Path(runs_dir) / "miniflow.db")
    if store.get_run(run_id) is None:
        typer.secho(f"✗ Unknown run: {run_id}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    if store.request_cancel(run_id):
        typer.echo("Cancel requested. The running engine will stop the jobs and clean up.")
        typer.echo(f"Check progress: miniflow status {run_id}")
    else:
        status = store.get_run(run_id)["status"]
        typer.echo(f"Run is already {status}; too late to cancel.")

def _execute(scheduler, runs_dir: str, run_id: str, executor) -> None:
    """Run with heartbeat, cross-process cancel, and Ctrl+C handling."""
    stop_watch = threading.Event()
    watch_for_cancel(Path(runs_dir) / "miniflow.db", run_id, scheduler, stop_watch)
    previous = _install_sigint(scheduler)
    try:
        scheduler.run(executor)
    finally:
        stop_watch.set()
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


def _report(workflow, scheduler) -> int:
    """Print the outcome. Returns the exit code (0 ok, 1 failed, 2 cancelled)."""
    for name in workflow.jobs:
        state = scheduler.state[name].value
        result = scheduler.results.get(name)
        line = f"{name:<12} {state}"
        if result and not result.success:
            line += f"  ({result.message})"
        n = scheduler.attempts.get(name, 0)
        if n > 1:
            line += f"  [{n} attempts]"
        typer.echo(line)
        if result and result.stdout.strip():
            typer.echo(f"    stdout: {result.stdout.strip()}")
        if result and result.stderr.strip():
            typer.echo(f"    stderr: {result.stderr.strip()}")
    typer.echo("\nTimeline:")
    if JobState.CANCELLED in scheduler.state.values():
        typer.secho("\nRun CANCELLED", fg=typer.colors.YELLOW)
        return 2
    return 1 if JobState.FAILED in scheduler.state.values() else 0

@app.command()
def recover(
    run_id: str = typer.Argument(None, help="Run to recover (default: every orphaned run)"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run data lives"),
    stale_after: float = typer.Option(
        10.0, "--stale-after", help="Seconds without a heartbeat before a run counts as crashed"),
) -> None:
    """Resume runs whose engine crashed."""
    store = StateStore(Path(runs_dir) / "miniflow.db")
    candidates = [r["run_id"] for r in store.list_runs(1000) if r["status"] == "RUNNING"]
    if run_id:
        candidates = [run_id] if run_id in candidates else []
    if not candidates:
        typer.echo("Nothing to recover.")
        return

    lookup = DockerContainerLookup()
    exit_code = 0
    for rid in candidates:
        typer.echo(f"Run {rid}")
        prepared = prepare_recovery(store, rid, lookup, stale_after, log=typer.echo)
        if prepared is None:
            typer.echo(f"  skipped: engine looks alive (heartbeat newer than "
                       f"{stale_after:g}s). Try again shortly.")
            continue
        scheduler, _plan = prepared
        run = store.get_run(rid)
        _execute(scheduler, runs_dir, rid,
                 DockerJobExecutor(workspace=run["workspace"], run_id=rid, retain=True))
        typer.echo(f"\nRecovered run {rid}")
        exit_code = max(exit_code, _report(parse_workflow(run["workflow_yaml"]), scheduler))
    if exit_code:
        raise typer.Exit(code=exit_code)

def _open_store(runs_dir: str) -> StateStore:
    try:
        return StateStore(Path(runs_dir) / "miniflow.db")
    except sqlite3.Error as e:
        typer.secho(f"✗ Cannot open state database: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

@app.command()
def logs(
    run_id: str,
    job_id: str,
    attempt: int = typer.Option(None, "--attempt", "-a", help="Show only this attempt"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run data lives"),
) -> None:
    """Show the saved output of a job (every attempt, or one with --attempt)."""
    store = _open_store(runs_dir)
    if store.get_run(run_id) is None:
        typer.secho(f"✗ Unknown run: {run_id}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    rows = store.get_attempts(run_id, job_id)
    if not rows:
        typer.secho(f"✗ No attempts for job '{job_id}' (unknown job, or it never ran)",
                    fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    if attempt is not None:
        rows = [r for r in rows if r["attempt_no"] == attempt]
        if not rows:
            typer.secho(f"✗ Job '{job_id}' has no attempt #{attempt}",
                        fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)

    for a in rows:
        typer.echo(f"--- attempt {a['attempt_no']}  {a['status']}  "
                   f"exit={a['exit_code']}  {a['message'] or ''} ---")
        typer.echo(a["stdout"] or "(no stdout)")
        if a["stderr"]:
            typer.echo("[stderr]")
            typer.echo(a["stderr"])

@app.command()
def serve(
    port: int = typer.Option(8000, "--port"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run data lives"),
) -> None:
    """Start the web API on localhost (read-only in Phase 1)."""
    import os

    import uvicorn                      # imported here so the CLI works without the api extra
    os.environ["MINIFLOW_RUNS_DIR"] = runs_dir
    typer.echo(f"MiniFlow API: http://127.0.0.1:{port}/docs  (local only)")
    uvicorn.run("miniflow.api.app:app", host="127.0.0.1", port=port)

@app.command(hidden=True)
def execute(
    run_id: str,
    runs_dir: str = typer.Option("runs", "--runs-dir"),
) -> None:
    """(internal) Execute a run that already exists in the database."""
    store = _open_store(runs_dir)
    run = store.get_run(run_id)
    if run is None or run["status"] != "RUNNING":
        typer.secho(f"✗ Run {run_id} does not exist or is not RUNNING",
                    fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    if any(j["state"] != "PENDING" for j in store.get_jobs(run_id)):
        typer.secho(f"✗ Run {run_id} has already started. Use `recover` instead.",
                    fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    workflow = parse_workflow(run["workflow_yaml"])        # the snapshot
    missing = _missing_inputs(workflow, Path(run["workspace"]))
    if missing:
        for m in missing:
            typer.secho(f"✗ {m}", fg=typer.colors.RED, err=True)
        store.jobs_cancelled(run_id, list(workflow.jobs))   # no job ever starts
        store.run_finished(run_id, "FAILED")
        raise typer.Exit(code=1)
    scheduler = Scheduler.from_workflow(
        workflow, max_concurrency=run["max_concurrency"], recorder=store.recorder(run_id))
    _execute(scheduler, runs_dir, run_id,
             DockerJobExecutor(workspace=run["workspace"], run_id=run_id, retain=True))
    typer.echo(f"Workflow: {workflow.name}\n")
    code = _report(workflow, scheduler)
    if code:
        raise typer.Exit(code=code)

@app.command()
def run(
    path: str,
    max_concurrency: int = typer.Option(
        4, "--max-concurrency", "-j", min=1, help="Max jobs running at once"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run folders are created"),
    inputs: list[str] = typer.Option(
        None, "--input", "-i",
        help="Declared input as id=path (repeatable), or one plain path copied as-is"),
    sets: list[str] = typer.Option(None, "--set", help="Text input as id=value (repeatable)"),
) -> None:
    """Execute a workflow in Docker containers."""
    try:
        workflow = load_workflow(path)
    except WorkflowError as e:
        typer.secho(f"✗ Invalid: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    values, plain, problems = _collect_inputs(inputs, sets)
    if len(plain) > 1:
        problems.append("only one plain --input path is allowed; use --input id=path for declared inputs")
    problems += [f"Input not found: {p}" for p in plain if not Path(p).exists()]
    resolved, more = resolve_inputs(workflow.inputs, values, [])
    problems += more
    if problems:
        for p in problems:
            typer.secho(f"✗ {p}", fg=typer.colors.RED, err=True)
        if plain and workflow.inputs:
            typer.echo("Hint: a plain --input path is copied as-is. Declared inputs use "
                       "--input id=path.", err=True)
        raise typer.Exit(code=1)

    run_id, workspace = create_run_workspace(runs_dir, plain[0] if plain else None)
    materialize_inputs(Path(runs_dir).resolve() / run_id, workspace, resolved)

    store = StateStore(Path(runs_dir) / "miniflow.db")
    store.create_run(
        run_id, workflow.name, Path(path).read_text(encoding="utf-8"),
        str(workspace), list(workflow.jobs), max_concurrency)

    typer.echo(f"Run ID: {run_id}\nWorkspace: {workspace}\n")
    scheduler = Scheduler.from_workflow(
        workflow, max_concurrency=max_concurrency, recorder=store.recorder(run_id))
    _execute(scheduler, runs_dir, run_id,
             DockerJobExecutor(workspace=str(workspace), run_id=run_id, retain=True))

    typer.echo(f"Workflow: {workflow.name}  (max concurrency {max_concurrency})\n")
    code = _report(workflow, scheduler)
    if code:
        raise typer.Exit(code=code)

def _collect_inputs(input_args, set_args):
    """--input id=path / --set id=value -> (values, plain_paths, problems)."""
    values: dict[str, Provided] = {}
    plain: list[str] = []
    problems: list[str] = []
    for arg in input_args or []:
        m = _MAPPED.match(arg)
        if not m:
            plain.append(arg)
            continue
        pid, raw = m.groups()
        path = Path(raw)
        if not path.is_file():
            problems.append(f"{pid}: file not found: {raw}")
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            problems.append(f"{pid}: {raw} is not a UTF-8 text file")
            continue
        values.setdefault(pid, Provided()).files.append((path.name, content))
    for arg in set_args or []:
        pid, sep, value = arg.partition("=")
        if not sep:
            problems.append(f"--set expects id=value, got '{arg}'")
            continue
        values.setdefault(pid, Provided()).text = value
    return values, plain, problems

def _missing_inputs(workflow, workspace: Path) -> list[str]:
    missing = []
    for pid, spec in workflow.inputs.items():
        if not spec.required:
            continue
        if spec.type == "file" and not (workspace / spec.filename).is_file():
            missing.append(f"{pid}: required file {spec.filename} is not in the workspace")
        if spec.type == "text" and not spec.default and not (workspace / f"{pid}.txt").is_file():
            missing.append(f"{pid}: required value is missing")
    return missing