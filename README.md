# MiniFlow

A small durable workflow engine: YAML in, containers out. Inspired by
GitHub Actions and Temporal. Built in 14 days as a learning project.

## What it does
- Validates workflows (schema, unknown deps, duplicates, cycles)
- Runs jobs in Docker containers in dependency order, in parallel
- Retries with exponential backoff, timeouts, graceful cancellation
- Saves every run and attempt to SQLite
- Recovers after an engine crash by comparing SQLite with Docker

## Quick start
python3.12 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python scripts/build_images.py          # only needed for the orders workflow
python -m miniflow validate workflows/demo.yaml
python -m miniflow run workflows/demo.yaml
python -m miniflow status
python -m miniflow logs <run-id> integration

Requires Python 3.12 and a running Docker daemon.

## Docker Compose Quick Start (Full UI + Engine)

Run the full stack (React UI + FastAPI + SQLite + Docker job execution) in one command:

**Prerequisites:**
- Docker Desktop (Windows/macOS) or Docker Engine with Compose v2 (Linux)
- Optional: run `python scripts/build_images.py` once if you plan to run the `orders` workflows (`miniflow-validate:1`, etc.)

**Start:**
```bash
docker compose up --build
```
- UI: `http://localhost:3000`
- API: `http://localhost:8000/api/health`
- Data persistence: SQLite (`runs/miniflow.db`), logs, inputs, and workspaces are stored in `./runs` on your machine and survive restarts.

**Stop:**
```bash
docker compose down
```

**Environment & Docker Socket Security Notes:**
- `MINIFLOW_RUNS_DIR` (default `/app/runs` in Compose): where SQLite and run folders live inside the backend container.
- `MINIFLOW_HOST_RUNS_DIR` (optional): host path to `./runs` when launching sibling job containers; if omitted, MiniFlow auto-detects the host mount from Docker.
- `MINIFLOW_CORS_ORIGINS` (optional): comma-separated extra allowed CORS origins.
- **Security implication:** `compose.yaml` mounts `/var/run/docker.sock` into the backend container so MiniFlow can launch job containers on the host Docker daemon. Because access to the Docker socket grants root-equivalent control over the host's Docker daemon, this setup is intended for **local single-user evaluation and development only**, not untrusted multi-tenant hosting.

## Running the Released `v1.0.0` Container Image (GHCR)

Pre-built backend images are published to GitHub Container Registry on version tags:

```bash
docker pull ghcr.io/naginenitejaswani/miniflow:1.0.0
```

> **Note:** This image contains the **MiniFlow backend API and workflow engine only** — by itself it does not include the React UI or job-container execution setup. To run the full application using the released image:
> 1. Clone this repository (for `compose.yaml` and the frontend).
> 2. In `compose.yaml`, replace `build:` under `backend` with `image: ghcr.io/naginenitejaswani/miniflow:1.0.0` (keeping the `./runs:/app/runs` and `/var/run/docker.sock:/var/run/docker.sock` volume mounts).
> 3. Run `docker compose up`.

## Public Interactive Demo (GitHub Pages)
- Live static UI preview (mock data, no local setup required): `https://naginenitejaswani.github.io/miniflow/`
- 5-minute demo walkthrough script: [docs/demo-recording-plan.md](docs/demo-recording-plan.md)

## Example workflow
MiniFlow executes jobs based on their dependencies, supports parallel execution, and retries failed jobs according to the configured retry policy.

name: demo-pipeline

jobs:
  fetch:
    image: alpine:3.20
    command: ["sh", "-c", "echo fetching source; sleep 1; echo fetched"]

  unit_tests:
    needs: [fetch]
    image: alpine:3.20
    command: ["sh", "-c", "echo running unit tests; sleep 8; echo 42 passed"]

  lint:
    needs: [fetch]
    image: alpine:3.20
    command: ["sh", "-c", "echo linting; sleep 8; echo no issues"]

  integration:
    needs: [fetch]
    image: alpine:3.20
    command:
      - sh
      - -c
      - 'n=$(cat /workspace/attempts.txt 2>/dev/null || echo 0); n=$((n+1)); echo $n > /workspace/attempts.txt; echo "integration attempt $n"; [ "$n" -ge 3 ]'
    retry:
      max_attempts: 4
      delay: 1
      backoff: 2

  package:
    needs: [unit_tests, lint, integration]
    image: alpine:3.20
    command: ["sh", "-c", "echo packaging; sleep 1; echo built"]

Dependency Diagram : 

                  fetch
                    |
          +---------+---------+
          |         |         |
     unit_tests    lint   integration
          |         |      (retries)
          +---------+---------+
                    |
                 package

## Commands

Command	                                        Purpose
miniflow validate <file>	                    Check a workflow without running it	
miniflow run <file> [--input ...] [-j N]	    Execute a workflow	
miniflow status [run-id] [--job J]	            Show saved state and attempts	
miniflow logs <run-id> <job-id>	                Show a job's output, per attempt	
miniflow cancel <run-id>	                    Stop a running workflow	
miniflow recover	                            Resume runs whose engine crashed	

## Architecture
docs/architecture.md

 workflow.yaml                    CLI: validate | run | status | logs | cancel | recover
      │                                        │
      ▼                                        ▼
 ┌─────────┐   ┌───────────┐        ┌─────────────────────┐
 │ Parser  │──►│ Validator │        │  StateStore (SQLite)│◄── status / logs
 │ (YAML)  │   │(schema,   │        │  runs                │
 └─────────┘   │ cycles)   │        │  job_executions      │
               └─────┬─────┘        │  job_attempts        │
                     ▼              └──────────▲───────────┘
              ┌──────────────┐                 │ Recorder interface
              │  Scheduler   │─────────────────┘ (one transaction per change)
              │ states, deps,│
              │ retries,     │──── Executor interface ───┐
              │ cancel       │                           ▼
              └──────┬───────┘                  ┌───────────────────┐
        thread pool  │ (max concurrency)        │ DockerJobExecutor │
                     ▼                          │  adapter          │
         ┌──────────────────────┐               └─────────┬─────────┘
         │ jobs run in parallel │                         ▼
         │  [container][container]◄───────── Docker daemon (limits, labels,
         └──────────┬───────────┘             no network, SIGTERM→SIGKILL)
                    ▼
            shared workspace  runs/<run-id>/workspace/

 Crash recovery:   miniflow recover
     SQLite (what we recorded) + Docker labels (what really happened)
        → reconcile per job → Scheduler.restore() → run() continues

## Key design decisions

| # | Decision | Alternative Considered | Why We Chose It | Trade-off |
|---|---|---|---|---|
| 1 | Scheduler is independent of Docker and SQLite using interfaces (`Executor`, `Recorder`, `ContainerLookup`). | Direct Docker and SQLite calls inside the scheduler. | Enables fast testing, replaceable components, and independent recovery logic. | Requires additional adapter code. |
| 2 | Kahn's algorithm for dependency validation, cycle detection, and scheduling. | DFS-based approach. | Uses the same dependency logic as the scheduler and runs in O(V + E) time. | Error messages do not show the exact cycle path. |
| 3 | Threads instead of asyncio or processes. | Asyncio or multiprocessing. | Jobs execute inside Docker containers, so threads mainly wait for execution results. | Not a general solution for CPU-bound Python workloads. |
| 4 | **Single-writer rule:** Only the scheduler thread changes workflow state. | Locks around all state updates. | Simplifies state management and avoids state-update race conditions. | Requires strict discipline to ensure other components do not modify state. |
| 5 | Shared workspace folder per workflow run. | Artifact-based data exchange or separate volumes per job. | Simplest approach for execution on a single trusted machine. | Jobs are not isolated from each other within the shared workspace (L8). |


## Reliability
- 8 invariants checked after every failure experiment
- Crash-point sweep: crash before and after every DB write, plus during recovery
- 35 invalid workflows, random-graph property tests, container and database faults

## Limitations
docs/limitations.md

Limitation	                                explanation
Retry waits aren't durable (L3)	            A crash makes retrying jobs retry immediately
No fencing (L1)	                            A frozen engine that wakes late can overwrite results
Unknown outcome needs a human (L4)	        No container and not idempotent means UNKNOWN_OUTCOME
Shared workspace (L8)	                    Parallel jobs can overwrite each other's files
Logs truncated at 64 KB (L7)	            The tail, usually the real error, is lost
One machine, one SQLite file (L11)	        No scale-out


## Project layout
(Explain miniflow/, apps/, workflows/, tests/, docs/, scripts/.)

## Tests

pytest -m "not docker"    # fast, no Docker
pytest                    # everything (needs Docker and images)

