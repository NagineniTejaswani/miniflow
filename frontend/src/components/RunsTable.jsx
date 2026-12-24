import { Link } from "react-router-dom";
import { formatDuration, formatTime } from "../utils/format.js";
import StatusBadge from "./StatusBadge.jsx";

export default function RunsTable({ runs }) {
    return (
        <table className="table">
            <thead>
                <tr>
                    <th>Run</th>
                    <th>Workflow</th>
                    <th>Status</th>
                    <th>Started</th>
                    <th>Duration</th>
                </tr>
            </thead>
            <tbody>
                {runs.map((r) => (
                    <tr key={r.run_id}>
                        <td>
                            <Link to={`/runs/${r.run_id}`}>{r.run_id}</Link>
                        </td>
                        <td>{r.workflow_name}</td>
                        <td>
                            <StatusBadge status={r.status} />
                            {r.looks_crashed && <span className="badge badge-crashed">engine not responding</span>}
                        </td>
                        <td>{formatTime(r.created_at)}</td>
                        <td>{formatDuration(r.duration_seconds)}</td>
                    </tr>
                ))}
            </tbody>
        </table>
    );
}