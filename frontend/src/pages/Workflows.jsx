import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { useApi } from "../hooks/useApi.js";
import { formatTime } from "../utils/format.js";

export default function Workflows() {
    const navigate = useNavigate();
    const { data, error, loading, reload } = useApi(() => api.listWorkflows(), [], { refreshMs: 5000 });
    const [busyId, setBusyId] = useState(null);
    const [actionError, setActionError] = useState(null);

    async function startRun(workflow) {
        setBusyId(workflow.workflow_id);
        setActionError(null);
        try {
            const started = await api.startRun(workflow.workflow_id);
            navigate(`/runs/${started.run_id}`); // the run page already exists (Phase 2 rule)
        } catch (e) {
            setActionError(e); // e.g. "3 runs are already active"
            setBusyId(null);
        }
    }

    async function remove(workflow) {
        if (!window.confirm(`Delete workflow "${workflow.name}"? Its run history is kept.`)) return;
        setBusyId(workflow.workflow_id);
        setActionError(null);
        try {
            await api.deleteWorkflow(workflow.workflow_id);
            reload();
        } catch (e) {
            setActionError(e);
        } finally {
            setBusyId(null);
        }
    }

    return (
        <div>
            <div className="page-head">
                <h1>Workflows</h1>
                <Link className="btn" to="/workflows/new">New workflow</Link>
            </div>

            <ErrorBox error={actionError} />
            <ErrorBox error={error} onRetry={reload} />
            {loading && !data && <Loading />}
            {data && data.length === 0 && (
                <EmptyState title="No workflows yet">
                    <p>Workflow creation arrives in Phase 4. For now, save one with the seed script.</p>
                </EmptyState>
            )}
            {data && data.length > 0 && (
                <table className="table">
                    <thead>
                        <tr>
                            <th>Name</th><th>Jobs</th><th>Last run</th><th>Updated</th><th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        {data.map((w) => (
                            <tr key={w.workflow_id}>
                                <td><Link to={`/workflows/${w.workflow_id}`}>{w.name}</Link></td>
                                <td>{w.job_count ?? "?"}</td>
                                <td>
                                    {w.last_run_id ? (
                                        <Link to={`/runs/${w.last_run_id}`}><StatusBadge status={w.last_run_status} /></Link>
                                    ) : (
                                        "—"
                                    )}
                                </td>
                                <td>{formatTime(w.updated_at)}</td>
                                <td className="actions">
                                    <button disabled={busyId === w.workflow_id} onClick={() => startRun(w)}>Run</button>
                                    <button
                                        disabled={busyId === w.workflow_id || w.has_running_run}
                                        title={w.has_running_run ? "A run is active" : ""}
                                        onClick={() => remove(w)}
                                    >
                                        Delete
                                    </button>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            )}
        </div>
    );
}