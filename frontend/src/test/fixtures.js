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
    ...overrides,
});