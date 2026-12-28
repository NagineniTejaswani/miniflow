import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { useApi } from "../hooks/useApi.js";
import { formatTime } from "../utils/format.js";
import WorkflowRunDialog from "../components/WorkflowRunDialog.jsx";

export default function Workflows() {
    const { data, error, loading, reload } = useApi(() => api.listWorkflows(), [], { refreshMs: 3000 });
    const [busyId, setBusyId] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [notice, setNotice] = useState(null);
    const [dialogFor, setDialogFor] = useState(null);


    async function startRun(workflow) {
        setBusyId(workflow.workflow_id);
        setActionError(null);
        setNotice(null);
        try {
            const started = await api.startRun(workflow.workflow_id);
            setNotice({ text: `Started a run of "${workflow.name}".`, runId: started.run_id });
            reload(); // the Active count goes up right away
        } catch (e) {
            setActionError(e);
        } finally {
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

    function onRun(workflow) {
        if (workflow.inputs.length > 0) setDialogFor(workflow); // something to ask: same dialog as everywhere
        else startRun(workflow);
    }

    return (
        <div>
            <div className="page-head">
                <h1>Workflows</h1>
                <Link className="btn" to="/workflows/new">New workflow</Link>
            </div>

            {notice && (
                <div className="notice">
                    {notice.text} <Link to={`/runs/${notice.runId}`}>Open it</Link>
                </div>
            )}
            <ErrorBox error={actionError} />
            <ErrorBox error={error} onRetry={reload} />
            {loading && !data && <Loading />}
            {data && data.length === 0 && (
                <EmptyState title="No workflows yet">
                    <p><Link to="/workflows/new">Create your first workflow</Link>, or start from a template.</p>
                </EmptyState>
            )}
            {data && data.length > 0 && (
                <table className="table">
                    <thead>
                        <tr>
                            <th>Name</th><th>Jobs</th><th>Active</th><th>Runs</th><th>Last run</th><th>Updated</th><th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        {data.map((w) => (
                            <tr key={w.workflow_id}>
                                <td><Link to={`/workflows/${w.workflow_id}`}>{w.name}</Link></td>
                                <td>{w.job_count ?? "?"}</td>
                                <td>
                                    {w.active_runs > 0 ? <strong>{w.active_runs} running</strong> : "0"}
                                    {w.crashed_runs > 0 && <span className="badge badge-crashed">{w.crashed_runs} not responding</span>}
                                </td>
                                <td>{w.total_runs}</td>
                                <td>
                                    {w.last_run_id ? (
                                        <Link to={`/runs/${w.last_run_id}`}><StatusBadge status={w.last_run_status} /></Link>
                                    ) : "—"}
                                </td>
                                <td>{formatTime(w.updated_at)}</td>
                                <td className="actions">
                                    <button disabled={busyId === w.workflow_id} onClick={() => onRun(w)}
                                        title="Run. Workflows with inputs open a dialog first.">
                                        {w.inputs.length > 0 ? "Run…" : "Run"}
                                    </button>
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
            {dialogFor && (
                <WorkflowRunDialog
                    workflow={dialogFor}
                    onClose={() => setDialogFor(null)}
                    onStarted={(started) => {
                        setNotice({ text: `Started a run of "${dialogFor.name}".`, runId: started.run_id });
                        reload();
                    }}
                />
            )}
        </div>
    );
}