import { formatDuration } from "../utils/format.js";
import { computeLayers } from "../utils/graph.js";

export default function JobGraph({ jobs, selected, onSelect }) {
    // computeLayers wants `id`; the API calls it `job_id`.
    const layers = computeLayers(jobs.map((j) => ({ ...j, id: j.job_id })));
    return (
        <div className="layers" aria-label="Job graph">
            {layers.map((layer, i) => (
                <div className="layer" key={i}>
                    <div className="layer-title">Level {i + 1}</div>
                    {layer.map((job) => (
                        <button
                            key={job.job_id}
                            className={`job-node state-${job.state.toLowerCase()}${selected === job.job_id ? " selected" : ""}`}
                            aria-pressed={selected === job.job_id}
                            onClick={() => onSelect(job.job_id)}
                        >
                            <strong>{job.job_id}</strong>
                            <span className="job-state">{job.state}</span>
                            {job.attempts > 0 && (
                                <span className="job-meta">
                                    {job.attempts} attempt{job.attempts === 1 ? "" : "s"}
                                </span>
                            )}
                            {job.duration_seconds != null && (
                                <span className="job-meta">{formatDuration(job.duration_seconds)}</span>
                            )}
                        </button>
                    ))}
                </div>
            ))}
        </div>
    );
}