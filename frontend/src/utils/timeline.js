/**
 * jobs: [{ job_id, state, started_at, finished_at }]  (ISO strings or null)
 * Returns { rows, notStarted, totalMs } where each row has left/width in percent.
 * A job with no finished_at is still going, so it ends at `now`.
 */
export function computeTimeline(jobs, now = Date.now()) {
    const started = jobs
        .filter((j) => j.started_at)
        .map((j) => {
            const start = Date.parse(j.started_at);
            const end = j.finished_at ? Date.parse(j.finished_at) : now;
            return { job: j, start, end: Math.max(end, start) };
        });
    const notStarted = jobs.filter((j) => !j.started_at).map((j) => j.job_id);
    if (started.length === 0) return { rows: [], notStarted, totalMs: 0 };

    const t0 = Math.min(...started.map((s) => s.start));
    const t1 = Math.max(...started.map((s) => s.end));
    const total = Math.max(t1 - t0, 1);

    const rows = started
        .sort((a, b) => a.start - b.start)
        .map(({ job, start, end }) => {
            const left = ((start - t0) / total) * 100;
            const width = Math.min(Math.max(((end - start) / total) * 100, 1), 100 - left);
            return {
                job_id: job.job_id,
                state: job.state,
                offsetMs: start - t0,
                durationMs: end - start,
                left,
                width,
            };
        });
    return { rows, notStarted, totalMs: t1 - t0 };
}