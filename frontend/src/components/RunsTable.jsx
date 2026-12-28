import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { formatDuration, formatTime } from "../utils/format.js";
import StatusBadge from "./StatusBadge.jsx";

export default function RunsTable({ runs, showWorkflow = true, actions = null }) {
    return (
        <div className="table-wrap">
            <table className="table">
                <thead>
                    <tr>
                        <th>Run</th>
                        {showWorkflow && <th>Workflow</th>}
                        <th>Status</th>
                        <th>Started</th>
                        <th>Duration</th>
                        {actions && <th>Actions</th>}
                    </tr>
                </thead>
                <tbody>
                    {runs.map((r) => (
                        <tr key={r.run_id}>
                            <td className="mono">
                                <Link to={`/runs/${r.run_id}`}>{r.run_id}</Link>
                            </td>
                            {showWorkflow && (
                                <td>
                                    <Link to={`/runs?workflow=${encodeURIComponent(r.workflow_name)}`} style={{ color: "var(--text-primary)" }}>
                                        {r.workflow_name}
                                    </Link>
                                </td>
                            )}
                            <td>
                                <StatusBadge status={r.status} />
                                {r.looks_crashed && (
                                    <span className="badge badge-crashed">
                                        <AlertTriangle size={11} aria-hidden="true" />
                                        engine not responding
                                    </span>
                                )}
                            </td>
                            <td className="muted">{formatTime(r.created_at)}</td>
                            <td className="mono">{formatDuration(r.duration_seconds)}</td>
                            {actions && <td className="actions">{actions(r)}</td>}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
