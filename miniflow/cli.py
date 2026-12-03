import typer

from .parser import WorkflowError, load_workflow
from .docker_executor import DockerJobExecutor
from .scheduler import Scheduler
from .timeline import format_timeline
app = typer.Typer(help="MiniFlow: a tiny durable workflow engine.")
from pathlib import Path
from .workspace import create_run_workspace
from .storage import StateStore

@app.callback()
def main() -> None:
    """MiniFlow CLI."""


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
    scheduler.run(DockerJobExecutor(workspace=str(workspace)))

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

    typer.echo("\nTimeline:")
    typer.echo(format_timeline(scheduler.timeline))

    if any(s.value == "FAILED" for s in scheduler.state.values()):
        raise typer.Exit(code=1)