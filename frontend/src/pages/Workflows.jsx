import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Pencil, Play, Plus, Search, Trash2 } from "lucide-react";
import { api } from "../api/client.js";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import WorkflowRunDialog from "../components/WorkflowRunDialog.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";
import { formatTime } from "../utils/format.js";

const FILTERS = [
    { id: "all", label: "All" },
    { id: "active", label: "Active" },
    { id: "crashed", label: "Crashed" },
    { id: "inputs", label: "With inputs" },
];

export default function Workflows() {
    const { settings } = useSettings();
    const { data, error, loading, reload } = useApi(() => api.listWorkflows(), [], {
        refreshMs: settings.pollingIntervalMs,
    });
    const [busyId, setBusyId] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [notice, setNotice] = useState(null);
    const [dialogFor, setDialogFor] = useState(null);
    const [confirmDelete, setConfirmDelete] = useState(null);
    const [search, setSearch] = useState("");
    const [filter, setFilter] = useState("all");

    async function startRun(workflow) {
        setBusyId(workflow.workflow_id);
        setActionError(null);
        setNotice(null);
        try {
            const started = await api.startRun(workflow.workflow_id);
            setNotice({ text: `Started a run of "${workflow.name}".`, runId: started.run_id });
            reload();
        } catch (e) {
            setActionError(e);
        } finally {
            setBusyId(null);
        }
    }

    async function executeDelete() {
        if (!confirmDelete) return;
        const workflow = confirmDelete;
        setBusyId(workflow.workflow_id);
        setActionError(null);
        try {
            await api.deleteWorkflow(workflow.workflow_id);
            setConfirmDelete(null);
            reload();
        } catch (e) {
            setActionError(e);
            setConfirmDelete(null);
        } finally {
            setBusyId(null);
        }
    }

    function onRun(workflow) {
        if ((workflow.inputs?.length ?? 0) > 0) setDialogFor(workflow);
        else startRun(workflow);
    }

    const filtered = useMemo(() => {
        if (!data) return [];
        const q = search.trim().toLowerCase();
        return data.filter((w) => {
            if (q && !w.name.toLowerCase().includes(q)) return false;
            if (filter === "active" && w.active_runs === 0) return false;
            if (filter === "crashed" && w.crashed_runs === 0) return false;
            if (filter === "inputs" && (w.inputs?.length ?? 0) === 0) return false;
            return true;
        });
    }, [data, search, filter]);

    return (
        <div>
            <div className="page-head">
                <div>
                    <h1>Workflows</h1>
                    <p className="page-subtitle">Manage YAML workflow definitions, inputs, and executions.</p>
                </div>
                <Link className="btn" to="/workflows/new">
                    <Plus size={15} aria-hidden="true" />
                    New workflow
                </Link>
            </div>

            {notice && (
                <div className="notice">
                    <span>{notice.text}</span>
                    <Link to={`/runs/${notice.runId}`}>Open it</Link>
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
                <>
                    <div className="toolbar">
                        <div className="search-input-wrap">
                            <Search size={14} aria-hidden="true" />
                            <input
                                type="search"
                                aria-label="Search workflows"
                                placeholder="Search workflows…"
                                value={search}
                                onChange={(e) => setSearch(e.target.value)}
                            />
                        </div>
                        <div className="filter-pills" role="group" aria-label="Filter workflows">
                            {FILTERS.map((f) => (
                                <button
                                    key={f.id}
                                    type="button"
                                    className={`filter-pill ${filter === f.id ? "active" : ""}`}
                                    onClick={() => setFilter(f.id)}
                                >
                                    {f.label}
                                </button>
                            ))}
                        </div>
                    </div>

                    {filtered.length === 0 ? (
                        <EmptyState title="No workflows match">
                            <p>Try clearing your search or filter selection.</p>
                        </EmptyState>
                    ) : (
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th>Name</th>
                                        <th>Jobs</th>
                                        <th>Active</th>
                                        <th>Runs</th>
                                        <th>Last run</th>
                                        <th>Updated</th>
                                        <th>Actions</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {filtered.map((w) => {
                                        const hasInputs = (w.inputs?.length ?? 0) > 0;
                                        return (
                                            <tr key={w.workflow_id}>
                                                <td>
                                                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                                                        <Link to={`/workflows/${w.workflow_id}`} style={{ fontWeight: 500 }}>
                                                            {w.name}
                                                        </Link>
                                                        {hasInputs && (
                                                            <span className="badge badge-violet">
                                                                {w.inputs.length} input{w.inputs.length === 1 ? "" : "s"}
                                                            </span>
                                                        )}
                                                    </div>
                                                </td>
                                                <td className="mono">{w.job_count ?? "?"}</td>
                                                <td>
                                                    {w.active_runs > 0 ? (
                                                        <strong style={{ color: "#93c5fd" }}>{w.active_runs} running</strong>
                                                    ) : (
                                                        <span className="muted">0</span>
                                                    )}
                                                    {w.crashed_runs > 0 && (
                                                        <span className="badge badge-crashed">
                                                            <AlertTriangle size={11} aria-hidden="true" />
                                                            {w.crashed_runs} not responding
                                                        </span>
                                                    )}
                                                </td>
                                                <td className="mono">{w.total_runs}</td>
                                                <td>
                                                    {w.last_run_id ? (
                                                        <Link to={`/runs/${w.last_run_id}`}>
                                                            <StatusBadge status={w.last_run_status} />
                                                        </Link>
                                                    ) : (
                                                        <span className="muted">—</span>
                                                    )}
                                                </td>
                                                <td className="muted">{formatTime(w.updated_at)}</td>
                                                <td className="actions">
                                                    <button
                                                        type="button"
                                                        className="btn-sm"
                                                        disabled={busyId === w.workflow_id}
                                                        onClick={() => onRun(w)}
                                                        title="Run. Workflows with inputs open a dialog first."
                                                    >
                                                        <Play size={12} aria-hidden="true" />
                                                        {hasInputs ? "Run…" : "Run"}
                                                    </button>
                                                    <Link
                                                        className="btn-secondary btn-sm"
                                                        to={`/workflows/${w.workflow_id}/edit`}
                                                        title="Edit YAML"
                                                    >
                                                        <Pencil size={12} aria-hidden="true" />
                                                        Edit
                                                    </Link>
                                                    <button
                                                        type="button"
                                                        className="btn-danger btn-sm"
                                                        disabled={busyId === w.workflow_id || w.has_running_run}
                                                        title={w.has_running_run ? "A run is active" : "Delete workflow"}
                                                        onClick={() => setConfirmDelete(w)}
                                                    >
                                                        <Trash2 size={12} aria-hidden="true" />
                                                        Delete
                                                    </button>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    )}
                </>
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

            <ConfirmDialog
                open={Boolean(confirmDelete)}
                title="Delete workflow"
                message={confirmDelete ? `Delete workflow "${confirmDelete.name}"? Its run history is kept.` : ""}
                confirmLabel="Delete"
                danger
                busy={Boolean(confirmDelete && busyId === confirmDelete.workflow_id)}
                onConfirm={executeDelete}
                onCancel={() => setConfirmDelete(null)}
            />
        </div>
    );
}
