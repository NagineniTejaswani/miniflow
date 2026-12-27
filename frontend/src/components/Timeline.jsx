import { formatDuration } from "../utils/format.js";
import { computeTimeline } from "../utils/timeline.js";

export default function Timeline({ jobs, now }) {
    const { rows, notStarted, totalMs } = computeTimeline(jobs, now);
    if (rows.length === 0) return <p className="muted">No job has started yet.</p>;
    return (
        <div className="timeline" aria-label="Timeline">
            {rows.map((r) => (
                <div className="tl-row" key={r.job_id}>
                    <span className="tl-label">{r.job_id}</span>
                    <div className="tl-track">
                        <div
                            className={`tl-bar state-${r.state.toLowerCase()}`}
                            style={{ left: `${r.left}%`, width: `${r.width}%` }}
                            title={`starts +${formatDuration(r.offsetMs / 1000)}, takes ${formatDuration(r.durationMs / 1000)}`}
                        />
                    </div>
                    <span className="tl-time">{formatDuration(r.durationMs / 1000)}</span>
                </div>
            ))}
            <p className="muted">
                Total span {formatDuration(totalMs / 1000)}. Bars that overlap ran at the same time.
                {notStarted.length > 0 && <> Not started: {notStarted.join(", ")}.</>}
            </p>
        </div>
    );
}