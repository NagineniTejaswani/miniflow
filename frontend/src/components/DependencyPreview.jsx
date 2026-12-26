import { computeLayers } from "../utils/graph.js";

export default function DependencyPreview({ jobs }) {
    const layers = computeLayers(jobs);
    return (
        <div className="layers" aria-label="Dependency preview">
            {layers.map((layer, i) => (
                <div className="layer" key={i}>
                    <div className="layer-title">
                        Level {i + 1}
                        {layer.length > 1 ? " (independent)" : ""}
                    </div>
                    {layer.map((job) => (
                        <div className="job-box" key={job.id}>
                            <strong>{job.id}</strong>
                            <div className="job-meta">{job.image}</div>
                            {job.needs.length > 0 && <div className="job-meta">needs: {job.needs.join(", ")}</div>}
                            {job.max_attempts > 1 && (
                                <div className="job-meta">retries: up to {job.max_attempts} attempts</div>
                            )}
                        </div>
                    ))}
                </div>
            ))}
        </div>
    );
}