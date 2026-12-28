import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Clock, RotateCw, Slash, XCircle } from "lucide-react";
import { formatDuration } from "../utils/format.js";
import { computeLayers } from "../utils/graph.js";

const STATE_ICON = {
    SUCCESS: CheckCircle2,
    FAILED: XCircle,
    RETRYING: RotateCw,
    CANCELLED: Slash,
    SKIPPED: Slash,
    PENDING: Clock,
    READY: Clock,
};

function computeRelatedSet(jobs, selected) {
    if (!selected) return null;
    const byId = new Map(jobs.map((j) => [j.job_id, j]));
    if (!byId.has(selected)) return null;

    const children = new Map();
    for (const j of jobs) {
        for (const dep of j.needs || []) {
            if (!children.has(dep)) children.set(dep, []);
            children.get(dep).push(j.job_id);
        }
    }

    const related = new Set([selected]);
    const upQueue = [...(byId.get(selected).needs || [])];
    while (upQueue.length > 0) {
        const id = upQueue.shift();
        if (related.has(id)) continue;
        related.add(id);
        const node = byId.get(id);
        if (node) upQueue.push(...(node.needs || []));
    }

    const downQueue = [...(children.get(selected) || [])];
    while (downQueue.length > 0) {
        const id = downQueue.shift();
        if (related.has(id)) continue;
        related.add(id);
        downQueue.push(...(children.get(id) || []));
    }
    return related;
}

export default function JobGraph({ jobs, selected, onSelect }) {
    const layers = computeLayers(jobs.map((j) => ({ ...j, id: j.job_id })));
    const related = useMemo(() => computeRelatedSet(jobs, selected), [jobs, selected]);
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
            const toEl = nodeRefs.current[job.job_id];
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
                    key: `${dep}->${job.job_id}`,
                    from: dep,
                    to: job.job_id,
                    d: `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`,
                });
            }
        }
        setEdges(next);
    }, [jobs, selected]);

    return (
        <div className="dag-container" aria-label="Job graph">
            <div className="dag-canvas" ref={canvasRef}>
                {edges.length > 0 && (
                    <svg className="dag-svg" aria-hidden="true">
                        {edges.map((e) => {
                            const target = jobs.find((j) => j.job_id === e.to);
                            const isRunningEdge = target && (target.state === "RUNNING" || target.state === "RETRYING");
                            const inPath = related ? related.has(e.from) && related.has(e.to) : false;
                            const cls = [
                                "dag-edge",
                                isRunningEdge ? "running" : "",
                                related ? (inPath ? "highlighted" : "muted-edge") : "",
                            ]
                                .filter(Boolean)
                                .join(" ");
                            return <path key={e.key} d={e.d} className={cls} />;
                        })}
                    </svg>
                )}

                <div className="layers">
                    {layers.map((layer, i) => (
                        <div className="layer" key={i}>
                            <div className="layer-title">Level {i + 1}</div>
                            {layer.map((job) => {
                                const isSelected = selected === job.job_id;
                                const inPath = related ? related.has(job.job_id) : false;
                                const dimmed = Boolean(related && !inPath);
                                const Icon = STATE_ICON[job.state];
                                return (
                                    <button
                                        type="button"
                                        key={job.job_id}
                                        ref={(el) => {
                                            if (el) nodeRefs.current[job.job_id] = el;
                                            else delete nodeRefs.current[job.job_id];
                                        }}
                                        className={`job-node state-${job.state.toLowerCase()}${isSelected ? " selected" : ""}${inPath && !isSelected ? " in-path" : ""}${dimmed ? " dimmed" : ""}`}
                                        aria-pressed={isSelected}
                                        onClick={() => onSelect(job.job_id)}
                                    >
                                        <div className="job-node-head">
                                            <span className="job-node-title">
                                                {job.state === "RUNNING" ? (
                                                    <span className="pulse-dot" aria-hidden="true" />
                                                ) : Icon ? (
                                                    <Icon size={14} aria-hidden="true" />
                                                ) : null}
                                                <strong>{job.job_id}</strong>
                                            </span>
                                            <span className="job-state">{job.state}</span>
                                        </div>
                                        <div className="job-node-meta">
                                            {job.attempts > 0 ? (
                                                <span>
                                                    {job.attempts} attempt{job.attempts === 1 ? "" : "s"}
                                                </span>
                                            ) : (
                                                <span>not started</span>
                                            )}
                                            {job.duration_seconds != null && (
                                                <span className="mono">{formatDuration(job.duration_seconds)}</span>
                                            )}
                                        </div>
                                    </button>
                                );
                            })}
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
