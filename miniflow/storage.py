import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import uuid
from .executor import JobResult
from .models import JobState
import time

DEFAULT_STALE_AFTER = 10.0
RUN_STATUSES = ("RUNNING", "SUCCESS", "FAILED", "CANCELLED")
MAX_LOG_CHARS = 65_536

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id          TEXT PRIMARY KEY,
    workflow_name   TEXT NOT NULL,
    workflow_yaml   TEXT NOT NULL,
    workspace       TEXT NOT NULL,
    max_concurrency INTEGER NOT NULL,
    status          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    finished_at     TEXT
);

CREATE TABLE IF NOT EXISTS job_executions (
    run_id     TEXT NOT NULL REFERENCES runs(run_id),
    job_id     TEXT NOT NULL,
    state      TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, job_id)
);

CREATE TABLE IF NOT EXISTS job_attempts (
    attempt_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL,
    job_id       TEXT NOT NULL,
    attempt_no   INTEGER NOT NULL,
    status       TEXT NOT NULL,
    exit_code    INTEGER,
    failure_kind TEXT,
    message      TEXT,
    stdout       TEXT,
    stderr       TEXT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    UNIQUE (run_id, job_id, attempt_no),
    FOREIGN KEY (run_id, job_id) REFERENCES job_executions(run_id, job_id)
);

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    yaml        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
"""

def run_looks_crashed(run, stale_after: float = DEFAULT_STALE_AFTER,
                      now: float | None = None) -> bool:
    """Same rule as StateStore.claim_run: RUNNING with a stale (or missing) heartbeat."""
    if run["status"] != "RUNNING":
        return False
    now = time.time() if now is None else now
    return (run["heartbeat_at"] or 0) <= now - stale_after

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

class StateStore:
    """Durable state in SQLite. Every public write is ONE transaction."""

    def __init__(self, db_path, timeout: float = 5.0) -> None:
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=timeout)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(runs)")}
        wanted = {"cancel_requested": "INTEGER NOT NULL DEFAULT 0",
                  "heartbeat_at": "REAL"}
        with self.conn:
            for name, ddl in wanted.items():
                if name not in cols:
                    self.conn.execute(f"ALTER TABLE runs ADD COLUMN {name} {ddl}")

    def request_cancel(self, run_id: str) -> bool:
        """True if the request was recorded. False if the run is unknown or already
        finished. One statement, so it cannot interleave with run_finished()."""
        with self.conn:
            cur = self.conn.execute(
                "UPDATE runs SET cancel_requested=1 WHERE run_id=? AND status='RUNNING'",
                (run_id,))
        return cur.rowcount == 1

    def is_cancel_requested(self, run_id: str) -> bool:
        row = self.conn.execute(
            "SELECT cancel_requested FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return bool(row and row["cancel_requested"])

    def jobs_cancelled(self, run_id: str, job_ids: list[str]) -> None:
        now = _now()
        with self.conn:
            self.conn.executemany(
                "UPDATE job_executions SET state='CANCELLED', updated_at=?"
                " WHERE run_id=? AND job_id=?",
                [(now, run_id, j) for j in job_ids])

    # ---------- writes ----------

    def create_run(self, run_id: str, workflow_name: str, workflow_yaml: str,
                   workspace: str, job_ids: list[str], max_concurrency: int) -> None:
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO runs (run_id, workflow_name, workflow_yaml, workspace,"
                " max_concurrency, status, created_at, heartbeat_at)"
                " VALUES (?, ?, ?, ?, ?, 'RUNNING', ?, ?)",
                (run_id, workflow_name, workflow_yaml, workspace,
                 max_concurrency, now, time.time()))
            self.conn.executemany(
                "INSERT INTO job_executions (run_id, job_id, state, updated_at)"
                " VALUES (?, ?, 'PENDING', ?)",
                [(run_id, j, now) for j in job_ids])

    def job_started(self, run_id: str, job_id: str) -> None:
        now = _now()
        with self.conn:
            n = self.conn.execute(
                "SELECT COALESCE(MAX(attempt_no), 0) + 1 FROM job_attempts"
                " WHERE run_id=? AND job_id=?", (run_id, job_id)).fetchone()[0]
            self.conn.execute(
                "INSERT INTO job_attempts (run_id, job_id, attempt_no, status, started_at)"
                " VALUES (?, ?, ?, 'RUNNING', ?)", (run_id, job_id, n, now))
            self.conn.execute(
                "UPDATE job_executions SET state='RUNNING', updated_at=?"
                " WHERE run_id=? AND job_id=?", (now, run_id, job_id))

    def job_finished(self, run_id: str, job_id: str, state: JobState,
                     result: JobResult, skipped: list[str]) -> None:
        """Result + new state + skipped downstream jobs: all or nothing."""
        now = _now()
        with self.conn:
            self.conn.execute(
                "UPDATE job_attempts SET status=?, exit_code=?, failure_kind=?,"
                " message=?, stdout=?, stderr=?, finished_at=?"
                " WHERE run_id=? AND job_id=? AND status='RUNNING'",
                (state.value, result.exit_code, result.kind.value, result.message,
                 result.stdout[:MAX_LOG_CHARS], result.stderr[:MAX_LOG_CHARS],
                 now, run_id, job_id))
            self.conn.execute(
                "UPDATE job_executions SET state=?, updated_at=?"
                " WHERE run_id=? AND job_id=?", (state.value, now, run_id, job_id))
            self.conn.executemany(
                "UPDATE job_executions SET state='SKIPPED', updated_at=?"
                " WHERE run_id=? AND job_id=?",
                [(now, run_id, j) for j in skipped])

    def attempt_failed(self, run_id: str, job_id: str, result: JobResult) -> None:
        """Close the attempt as FAILED and mark the job RETRYING. One transaction."""
        now = _now()
        with self.conn:
            self.conn.execute(
                "UPDATE job_attempts SET status='FAILED', exit_code=?, failure_kind=?,"
                " message=?, stdout=?, stderr=?, finished_at=?"
                " WHERE run_id=? AND job_id=? AND status='RUNNING'",
                (result.exit_code, result.kind.value, result.message,
                 result.stdout[:MAX_LOG_CHARS], result.stderr[:MAX_LOG_CHARS],
                 now, run_id, job_id))
            self.conn.execute(
                "UPDATE job_executions SET state='RETRYING', updated_at=?"
                " WHERE run_id=? AND job_id=?", (now, run_id, job_id))

    def run_finished(self, run_id: str, status: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE runs SET status=?, finished_at=? WHERE run_id=?",
                (status, _now(), run_id))

    # ---------- reads ----------

    def get_run(self, run_id: str):
        return self.conn.execute(
            "SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()

    def list_runs(self, limit: int = 20, offset: int = 0,
                  status: str | None = None, workflow: str | None = None):
        where, args = [], []
        if status:
            where.append("status=?")
            args.append(status)
        if workflow:
            where.append("workflow_name=?")
            args.append(workflow)
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        # `clause` is built only from the fixed fragments above; values stay as ? parameters
        return self.conn.execute(
            f"SELECT * FROM runs {clause} ORDER BY created_at DESC, rowid DESC"
            " LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()

    def count_runs(self, status: str | None = None, workflow: str | None = None) -> int:
        where, args = [], []
        if status:
            where.append("status=?")
            args.append(status)
        if workflow:
            where.append("workflow_name=?")
            args.append(workflow)
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        return self.conn.execute(
            f"SELECT COUNT(*) FROM runs {clause}", args).fetchone()[0]

    def count_by_status(self, since: str | None = None) -> dict[str, int]:
        sql, args = "SELECT status, COUNT(*) AS n FROM runs", []
        if since:
            sql += " WHERE created_at >= ?"
            args.append(since)
        rows = self.conn.execute(sql + " GROUP BY status", args).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def get_job_overview(self, run_id: str):
        """One row per job: state, attempt count, first start, last finish, last message."""
        return self.conn.execute(
            """SELECT j.job_id, j.state,
                 (SELECT COUNT(*) FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id) AS attempts,
                 (SELECT MIN(a.started_at) FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id) AS started_at,
                 (SELECT MAX(a.finished_at) FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id) AS finished_at,
                 (SELECT a.message FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id
                   ORDER BY a.attempt_no DESC LIMIT 1) AS message,
                 (SELECT a.failure_kind FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id
                   ORDER BY a.attempt_no DESC LIMIT 1) AS failure_kind
               FROM job_executions j WHERE j.run_id=? ORDER BY j.rowid""",
            (run_id,)).fetchall()

    def runs_with_unknown_outcome(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT run_id FROM job_attempts"
            " WHERE failure_kind='UNKNOWN_OUTCOME'").fetchall()
        return [r["run_id"] for r in rows]

    def get_jobs(self, run_id: str):
        """Current state of each job, with attempt count and last message."""
        return self.conn.execute(
            """SELECT j.job_id, j.state,
                 (SELECT COUNT(*) FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id) AS attempts,
                 (SELECT a.message FROM job_attempts a
                   WHERE a.run_id=j.run_id AND a.job_id=j.job_id
                   ORDER BY a.attempt_no DESC LIMIT 1) AS message
               FROM job_executions j WHERE j.run_id=? ORDER BY j.rowid""",
            (run_id,)).fetchall()

    def get_attempts(self, run_id: str, job_id: str):
        return self.conn.execute(
            "SELECT * FROM job_attempts WHERE run_id=? AND job_id=?"
            " ORDER BY attempt_no", (run_id, job_id)).fetchall()

    def recorder(self, run_id: str) -> "RunRecorder":
        return RunRecorder(self, run_id)

    def heartbeat(self, run_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE runs SET heartbeat_at=? WHERE run_id=? AND status='RUNNING'",
                (time.time(), run_id))

    def claim_run(self, run_id: str, stale_after: float) -> bool:
        """Take ownership of a run whose engine stopped heartbeating.
        One atomic statement: of two racing recoverers, exactly one gets True."""
        now = time.time()
        with self.conn:
            cur = self.conn.execute(
                "UPDATE runs SET heartbeat_at=? WHERE run_id=? AND status='RUNNING'"
                " AND COALESCE(heartbeat_at, 0) <= ?",
                (now, run_id, now - stale_after))
        return cur.rowcount == 1

        # ---------- saved workflows ----------

    def create_workflow(self, name: str, yaml_text: str) -> str:
        """Raises sqlite3.IntegrityError if the name is taken."""
        workflow_id, now = uuid.uuid4().hex[:12], _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO workflows (workflow_id, name, yaml, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)", (workflow_id, name, yaml_text, now, now))
        return workflow_id

    def update_workflow(self, workflow_id: str, name: str, yaml_text: str) -> bool:
        with self.conn:
            cur = self.conn.execute(
                "UPDATE workflows SET name=?, yaml=?, updated_at=? WHERE workflow_id=?",
                (name, yaml_text, _now(), workflow_id))
        return cur.rowcount == 1

    def delete_workflow(self, workflow_id: str) -> bool:
        with self.conn:
            cur = self.conn.execute(
                "DELETE FROM workflows WHERE workflow_id=?", (workflow_id,))
        return cur.rowcount == 1

    def get_workflow(self, workflow_id: str):
        return self.conn.execute(
            "SELECT * FROM workflows WHERE workflow_id=?", (workflow_id,)).fetchone()

    def get_workflow_by_name(self, name: str):
        return self.conn.execute(
            "SELECT * FROM workflows WHERE name=?", (name,)).fetchone()

    def list_workflows(self):
        return self.conn.execute(
            "SELECT * FROM workflows ORDER BY updated_at DESC, rowid DESC").fetchall()

    def latest_run_for(self, workflow_name: str):
        return self.conn.execute(
            "SELECT run_id, status FROM runs WHERE workflow_name=?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1", (workflow_name,)).fetchone()

    def has_running_run(self, workflow_name: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM runs WHERE workflow_name=? AND status='RUNNING' LIMIT 1",
            (workflow_name,)).fetchone() is not None

    def count_active_runs(self, stale_after: float = DEFAULT_STALE_AFTER) -> int:
        """RUNNING runs whose engine is alive. Crashed runs use no resources."""
        now = time.time()
        rows = self.conn.execute("SELECT * FROM runs WHERE status='RUNNING'").fetchall()
        return sum(1 for r in rows if not run_looks_crashed(r, stale_after, now))

    def workflow_run_counts(self, stale_after: float = DEFAULT_STALE_AFTER) -> dict:
        """{workflow_name: {"total", "active", "crashed"}} in two queries."""
        counts: dict[str, dict[str, int]] = {}
        for r in self.conn.execute(
                "SELECT workflow_name, COUNT(*) AS n FROM runs GROUP BY workflow_name"):
            counts[r["workflow_name"]] = {"total": r["n"], "active": 0, "crashed": 0}
        now = time.time()
        for r in self.conn.execute(
                "SELECT workflow_name, status, heartbeat_at FROM runs WHERE status='RUNNING'"):
            key = "crashed" if run_looks_crashed(r, stale_after, now) else "active"
            counts[r["workflow_name"]][key] += 1
        return counts

    def distinct_workflow_names(self) -> list[str]:
        """Names of saved workflows plus any name that has run history."""
        rows = self.conn.execute(
            "SELECT workflow_name AS n FROM runs UNION SELECT name AS n FROM workflows"
            " ORDER BY n").fetchall()
        return [r["n"] for r in rows]

class RunRecorder:
    """Binds a StateStore to one run, matching the scheduler's Recorder interface."""

    def __init__(self, store: StateStore, run_id: str) -> None:
        self.store = store
        self.run_id = run_id

    def job_started(self, job_id: str) -> None:
        self.store.job_started(self.run_id, job_id)

    def job_finished(self, job_id: str, state: JobState,
                     result: JobResult, skipped: list[str]) -> None:
        self.store.job_finished(self.run_id, job_id, state, result, skipped)

    def run_finished(self, status: str) -> None:
        self.store.run_finished(self.run_id, status)

    def attempt_failed(self, job_id: str, result: JobResult, delay: float) -> None:
        self.store.attempt_failed(self.run_id, job_id, result)

    def jobs_cancelled(self, job_ids: list[str]) -> None:
        self.store.jobs_cancelled(self.run_id, job_ids)