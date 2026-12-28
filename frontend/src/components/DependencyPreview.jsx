import { useLayoutEffect, useRef, useState } from "react";
import { computeLayers } from "../utils/graph.js";

export default function DependencyPreview({ jobs }) {
    const layers = computeLayers(jobs);
    const canvasRef = useRef(null);
    const nodeRefs = useRef({});
    const [edges, setEdges] = useState([]);

    useLayoutEffect(() => {
        const canvas = canvasRef.current;
        if (!canvas || typeof canvas.getBoundingClientRect !== "function") return;
        const cRect = canvas.getBoundingClientRect();
        if (cRect.width === 0 || cRect.height === 0) return;

        const next = [];
        for (const job of jobs) {
            const toEl = nodeRefs.current[job.id];
            if (!toEl) continue;
            const toRect = toEl.getBoundingClientRect();
            const x2 = toRect.left - cRect.left;
            const y2 = toRect.top - cRect.top + toRect.height / 2;

            for (const dep of job.needs || []) {
                const fromEl = nodeRefs.current[dep];
                if (!fromEl) continue;
                const fromRect = fromEl.getBoundingClientRect();
                const x1 = fromRect.right - cRect.left;
                const y1 = fromRect.top - cRect.top + fromRect.height / 2;
                const mx = (x1 + x2) / 2;
                next.push({
                    key: `${dep}->${job.id}`,
                    d: `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`,
                });
            }
        }
        setEdges(next);
    }, [jobs]);

    return (
        <div className="dag-container" aria-label="Dependency preview">
            <div className="dag-canvas" ref={canvasRef}>
                {edges.length > 0 && (
                    <svg className="dag-svg" aria-hidden="true">
                        {edges.map((e) => (
                            <path key={e.key} d={e.d} className="dag-edge" />
                        ))}
                    </svg>
                )}
                <div className="layers">
                    {layers.map((layer, i) => (
                        <div className="layer" key={i}>
                            <div className="layer-title">
                                Level {i + 1}
                                {layer.length > 1 ? " (independent)" : ""}
                            </div>
                            {layer.map((job) => (
                                <div
                                    className="job-box"
                                    key={job.id}
                                    ref={(el) => {
                                        if (el) nodeRefs.current[job.id] = el;
                                        else delete nodeRefs.current[job.id];
                                    }}
                                >
                                    <strong>{job.id}</strong>
                                    <div className="job-meta mono">{job.image}</div>
                                    {job.needs.length > 0 && (
                                        <div className="job-meta">needs: {job.needs.join(", ")}</div>
                                    )}
                                    {job.max_attempts > 1 && (
                                        <div className="job-meta">retries: up to {job.max_attempts} attempts</div>
                                    )}
                                </div>
                            ))}
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
