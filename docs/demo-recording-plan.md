# MiniFlow — 5-Minute Demo Recording Plan

A concise walkthrough script for recording a live portfolio demo of MiniFlow.

## 0:00 – 0:45 | Problem & Architecture Overview
- **Goal:** Show what MiniFlow is — a durable, YAML-driven workflow engine inspired by GitHub Actions and Temporal, built with Python, FastAPI, SQLite, Docker, and React.
- **Show:** `README.md` architecture diagram or `compose.yaml`.
- **Say:** "MiniFlow parses YAML DAGs, executes jobs in parallel inside isolated Docker containers, persists every state transition in SQLite, and can recover crashed runs."

## 0:45 – 1:30 | One-Command Startup (`docker compose up --build`)
- **Action:** Run `docker compose up` in the terminal and open `http://localhost:3000`.
- **Point out:** React UI served by Nginx on `:3000`, FastAPI backend on `:8000`, SQLite persisted in `./runs`, and `/var/run/docker.sock` mounted so MiniFlow launches real sibling job containers.

## 1:30 – 2:45 | Workflow Editor & Input Validation
- **Action:** Open **New workflow** (`/workflows/new`) and load a template (e.g., `parallel-pipeline` or `orders-pipeline`).
- **Show:**
  - Live YAML validation (make a quick typo or unknown dependency to show the validator catching it, then fix it).
  - Live **Dependency Preview** graph updating automatically.
  - Save the workflow.

## 2:45 – 4:00 | Running a Workflow & Inspecting Live Execution
- **Action:** Click **Run** on the workflow (provide `orders.csv` if using `orders-pipeline`).
- **Show:**
  - Redirect/open **Run Details** (`/runs/<id>`).
  - Watch jobs transition (`PENDING` → `RUNNING` → `SUCCESS`) in parallel.
  - Click a job node to inspect its **Timeline**, **Attempts**, and **Container Logs** (`stdout`/`stderr`).

## 4:00 – 4:40 | Durability, Retries & Crash Recovery
- **Action:** Open a failed/retrying run (or `retry-demo`) to show exponential backoff attempts, and briefly highlight a crashed run's **Recover** action (or `miniflow recover` in CLI) reconciling SQLite with Docker container labels.

## 4:40 – 5:00 | Wrap-Up & Public Links
- **Show:** The public **GitHub Pages Simulated Demo** (`https://naginenitejaswani.github.io/miniflow/`) and the `v1.0.0` GitHub Release / GHCR image.
- **Say:** "Recruiters can explore the UI instantly on GitHub Pages, or clone and run the full engine locally in one command with `docker compose up --build`."
