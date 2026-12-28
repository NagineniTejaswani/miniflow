import { formatDuration } from "../utils/format.js";
import { computeTimeline } from "../utils/timeline.js";

export default function Timeline({ jobs, now, selected, onSelect, attemptsByJob = {} }) {
    const { rows, notStarted, totalMs } = computeTimeline(jobs, now);
    if (rows.length === 0) {
        return (
            <div className="timeline" aria-label="Timeline">
                <p className="muted" style={{ margin: 0 }}>No job has started yet.</p>
            </div>
        );
    }

    const startedJobs = jobs.filter((j) => j.started_at);
    const t0 = Math.min(...startedJobs.map((j) => Date.parse(j.started_at)));
    const span = Math.max(totalMs, 1);

    return (
        <div className="timeline" aria-label="Timeline">
            <div className="tl-axis" aria-hidden="true">
                <span>Job</span>
                <div className="tl-axis-ticks">
                    <span>0.0s</span>
                    <span>{formatDuration(totalMs / 2000)}</span>
                    <span>{formatDuration(totalMs / 1000)}</span>
                </div>
                <span style={{ textAlign: "right" }}>Duration</span>
            </div>

            {rows.map((r) => {
                const isSelected = selected === r.job_id;
                const jobAttempts = attemptsByJob[r.job_id];
                const hasMultipleAttempts = Array.isArray(jobAttempts) && jobAttempts.length > 1;

                return (
                    <div
                        className={`tl-row ${isSelected ? "selected" : ""}`}
                        key={r.job_id}
                        role={onSelect ? "button" : undefined}
                        aria-label={onSelect ? `Timeline ${r.job_id}` : undefined}
                        tabIndex={onSelect ? 0 : undefined}
                        onClick={() => onSelect && onSelect(r.job_id)}
                        onKeyDown={(e) => {
                            if (onSelect && (e.key === "Enter" || e.key === " ")) {
                                e.preventDefault();
                                onSelect(r.job_id);
                            }
                        }}
                    >
                        <span className="tl-label" title={r.job_id}>
                            <span>{r.job_id}</span>
                        </span>
                        <div className="tl-track">
                            {hasMultipleAttempts ? (
                                jobAttempts.map((a) => {
                                    const s = a.started_at ? Date.parse(a.started_at) : t0;
                                    const e = a.finished_at ? Date.parse(a.finished_at) : now;
                                    const left = Math.max(0, ((s - t0) / span) * 100);
                                    const width = Math.min(Math.max(((Math.max(e, s) - s) / span) * 100, 1.5), 100 - left);
                                    return (
                                        <div
                                            key={a.attempt_no}
                                            className={`tl-bar-attempt state-${String(a.status).toLowerCase()}`}
                                            style={{ left: `${left}%`, width: `${width}%` }}
                                            title={`Attempt #${a.attempt_no} (${a.status}): ${formatDuration(a.duration_seconds)}`}
                                        />
                                    );
                                })
                            ) : (
                                <div
                                    className={`tl-bar state-${r.state.toLowerCase()}`}
                                    style={{ left: `${r.left}%`, width: `${r.width}%` }}
                                    title={`starts +${formatDuration(r.offsetMs / 1000)}, takes ${formatDuration(r.durationMs / 1000)}`}
                                />
                            )}
                        </div>
                        <span className="tl-time">{formatDuration(r.durationMs / 1000)}</span>
                    </div>
                );
            })}

            <p className="muted text-xs" style={{ margin: "10px 0 0" }}>
                Total span {formatDuration(totalMs / 1000)}. Bars that overlap ran at the same time.
                {notStarted.length > 0 && <> Not started: {notStarted.join(", ")}.</>}
            </p>
        </div>
    );
}
