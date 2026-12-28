export const run = (overrides = {}) => ({
    run_id: "r1",
    workflow_name: "pipe",
    status: "SUCCESS",
    created_at: "2026-01-01T10:00:00+00:00",
    finished_at: "2026-01-01T10:00:05+00:00",
    duration_seconds: 5,
    looks_crashed: false,
    cancel_requested: false,
    can_cancel: false,
    can_recover: false,
    ...overrides,
});

export const workflow = (overrides = {}) => ({
    workflow_id: "w1",
    name: "pipe",
    job_count: 4,
    created_at: "2026-01-01T09:00:00+00:00",
    updated_at: "2026-01-01T09:00:00+00:00",
    last_run_id: null,
    last_run_status: null,
    has_running_run: false,
    active_runs: 0,
    crashed_runs: 0,
    total_runs: 0,
    inputs: [],
    ...overrides,
});

export const jobView = (o = {}) => ({
    job_id: "a", state: "SUCCESS", needs: [], image: "alpine:3.20", attempts: 1,
    started_at: "2026-01-01T10:00:00+00:00", finished_at: "2026-01-01T10:00:02+00:00",
    duration_seconds: 2, message: "ok", failure_kind: null, ...o,
});

export const runDetail = (o = {}) => ({
    ...run(), max_concurrency: 4, job_counts: {}, jobs: [jobView()], ...o,
});

export const attempt = (o = {}) => ({
    attempt_no: 1, status: "SUCCESS", exit_code: 0, failure_kind: null, message: "ok",
    stdout: "hello", stderr: "", started_at: "2026-01-01T10:00:00+00:00",
    finished_at: "2026-01-01T10:00:02+00:00", duration_seconds: 2, ...o,
});