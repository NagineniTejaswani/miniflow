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

@app.command()
def run(
    path: str,
    max_concurrency: int = typer.Option(
        4, "--max-concurrency", "-j", min=1, help="Max jobs running at once"),
    input_path: str = typer.Option(
        None, "--input", "-i", help="File or folder copied into this run's workspace"),
    runs_dir: str = typer.Option("runs", "--runs-dir", help="Where run folders are created"),
) -> None:
    """Execute a workflow in Docker containers."""
    try:
        workflow = load_workflow(path)
    except WorkflowError as e:
        typer.secho(f"✗ Invalid: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    if input_path and not Path(input_path).exists():
        typer.secho(f"✗ Input not found: {input_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    run_id, workspace = create_run_workspace(runs_dir, input_path)
    store = StateStore(Path(runs_dir) / "miniflow.db")
    store.create_run(
        run_id, workflow.name, Path(path).read_text(encoding="utf-8"),
        str(workspace), list(workflow.jobs), max_concurrency)

    typer.echo(f"Run ID: {run_id}\nWorkspace: {workspace}\n")
    scheduler = Scheduler.from_workflow(
        workflow, max_concurrency=max_concurrency, recorder=store.recorder(run_id))
    stop_watch = threading.Event()
    watch_for_cancel(Path(runs_dir) / "miniflow.db", run_id, scheduler, stop_watch)
    previous = _install_sigint(scheduler)
    try:
        scheduler.run(DockerJobExecutor(workspace=str(workspace)))
    finally:
        stop_watch.set()
        if previous is not None:
            signal.signal(signal.SIGINT, previous)

    typer.echo(f"Workflow: {workflow.name}  (max concurrency {max_concurrency})\n")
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

    if JobState.CANCELLED in scheduler.state.values():
        typer.secho("\nRun CANCELLED", fg=typer.colors.YELLOW)
        raise typer.Exit(code=2)
    if any(s.value == "FAILED" for s in scheduler.state.values()):
        raise typer.Exit(code=1)