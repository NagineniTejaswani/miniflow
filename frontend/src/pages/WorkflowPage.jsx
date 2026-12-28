import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Activity, AlertTriangle, Layers, Pencil, Play, Sliders, Trash2, XCircle } from "lucide-react";
import { api } from "../api/client.js";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import Pagination from "../components/Pagination.jsx";
import RerunAction from "../components/RerunAction.jsx";
import RunsTable from "../components/RunsTable.jsx";
import WorkflowRunDialog from "../components/WorkflowRunDialog.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";
import { inputLabel } from "../utils/inputs.js";

const PAGE_SIZE = 20;

export default function WorkflowPage() {
    const { workflowId } = useParams();
    const navigate = useNavigate();
    const { settings } = useSettings();
    const [offset, setOffset] = useState(0);
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [showRun, setShowRun] = useState(false);
    const [confirmDelete, setConfirmDelete] = useState(false);

    const wf = useApi(() => api.getWorkflow(workflowId), [workflowId], {
        refreshMs: settings.pollingIntervalMs,
    });
    const name = wf.data?.name;
    const runs = useApi(
        () => (name ? api.listRuns({ workflow: name, limit: PAGE_SIZE, offset }) : Promise.resolve(null)),
        [name, offset],
        { refreshMs: settings.pollingIntervalMs },
    );
    const limits = useApi(() => api.limits(), [], { refreshMs: settings.pollingIntervalMs });

    function refreshAll() {
        wf.reload();
        runs.reload();
        limits.reload();
    }

    async function act(call, makeNotice) {
        setBusy(true);
        setNotice(null);
        setActionError(null);
        try {
            const result = await call();
            setNotice(makeNotice(result));
            setOffset(0);
            refreshAll();
        } catch (e) {
            setActionError(e);
        } finally {
            setBusy(false);
        }
    }

    const started = (r) => ({ text: `Started run ${r.run_id}.`, runId: r.run_id });

    async function executeDelete() {
        setBusy(true);
        try {
            await api.deleteWorkflow(workflowId);
            navigate("/workflows");
        } catch (e) {
            setActionError(e);
            setConfirmDelete(false);
            setBusy(false);
        }
    }

    if (wf.loading && !wf.data) return <Loading />;
    if (!wf.data) return <ErrorBox error={wf.error} onRetry={wf.reload} />;
    const w = wf.data;

    return (
        <div>
            <div className="breadcrumb">
                <Link to="/workflows">Workflows</Link>
                <span>/</span>
                <span>{w.name}</span>
            </div>

            <div className="page-head">
                <div>
                    <h1>{w.name}</h1>
                    <p className="page-subtitle">
                        {w.job_count != null ? `${w.job_count} job${w.job_count === 1 ? "" : "s"}` : "Workflow"} · Single-page overview and run history
                    </p>
                </div>
                <div className="actions">
                    <button type="button" className="btn" disabled={busy} onClick={() => setShowRun(true)}>
                        <Play size={14} aria-hidden="true" />
                        Run
                    </button>
                    <Link className="btn-secondary" to={`/workflows/${workflowId}/edit`}>
                        <Pencil size={14} aria-hidden="true" />
                        Edit YAML
                    </Link>
                    <button
                        type="button"
                        className="btn-danger"
                        disabled={busy || w.has_running_run}
                        onClick={() => setConfirmDelete(true)}
                        title={w.has_running_run ? "A run is active" : "Delete workflow"}
                    >
                        <Trash2 size={14} aria-hidden="true" />
                        Delete
                    </button>
                </div>
                {showRun && (
                    <WorkflowRunDialog
                        workflow={w}
                        onClose={() => setShowRun(false)}
                        onStarted={(r) => {
                            setNotice(started(r));
                            setOffset(0);
                            refreshAll();
                        }}
                    />
                )}
            </div>

            <div className="stats-strip">
                <span className="stats-item">
                    <Activity size={14} color="#60a5fa" aria-hidden="true" />
                    <strong>{w.active_runs} running now</strong>
                </span>
                {w.crashed_runs > 0 && (
                    <span className="stats-item">
                        <span className="badge badge-crashed">
                            <AlertTriangle size={11} aria-hidden="true" />
                            {w.crashed_runs} engine not responding
                        </span>
                    </span>
                )}
                <span className="stats-item">
                    <Layers size={14} aria-hidden="true" />
                    <span>{w.total_runs} runs total</span>
                </span>
                {limits.data && (
                    <span className="stats-item">
                        <Sliders size={14} aria-hidden="true" />
                        <span>
                            {limits.data.active_runs} of {limits.data.max_active_runs} run slots in use (shared by all workflows)
                        </span>
                    </span>
                )}
            </div>

            {w.inputs?.length > 0 && (
                <div className="surface-card section-block" style={{ padding: "12px 16px" }}>
                    <span className="text-xs muted" style={{ textTransform: "uppercase", letterSpacing: "0.05em", fontWeight: 600 }}>
                        Declared inputs
                    </span>
                    <p style={{ margin: "4px 0 0" }}>
                        Needs: {w.inputs.map(inputLabel).join("; ")}
                    </p>
                </div>
            )}

            {notice && (
                <div className="notice">
                    <span>{notice.text}</span>
                    {notice.runId && <Link to={`/runs/${notice.runId}`}>Open it</Link>}
                </div>
            )}
            <ErrorBox error={actionError} />
            <ErrorBox error={wf.error} />
            <ErrorBox error={runs.error} onRetry={runs.reload} />

            <div className="section-head">
                <h2 style={{ margin: 0 }}>Runs of this workflow</h2>
                <Link className="text-xs" to={`/runs?workflow=${encodeURIComponent(w.name)}`}>
                    View in the global Runs list
                </Link>
            </div>

            {runs.data && runs.data.items.length === 0 && (
                <EmptyState title="No runs yet">
                    <p>Press <strong>Run</strong> to start the first one.</p>
                </EmptyState>
            )}
            {runs.data && runs.data.items.length > 0 && (
                <>
                    <RunsTable
                        runs={runs.data.items}
                        showWorkflow={false}
                        actions={(r) => (
                            <>
                                {r.can_cancel && (
                                    <button
                                        type="button"
                                        className="btn-secondary btn-sm"
                                        disabled={busy}
                                        onClick={() => act(() => api.cancelRun(r.run_id), () => ({ text: `Cancel requested for ${r.run_id}.` }))}
                                    >
                                        <XCircle size={12} aria-hidden="true" />
                                        Cancel
                                    </button>
                                )}
                                <RerunAction
                                    run={r}
                                    disabled={busy}
                                    onStarted={(s) => {
                                        setNotice(started(s));
                                        setOffset(0);
                                        refreshAll();
                                    }}
                                />
                            </>
                        )}
                    />
                    <Pagination total={runs.data.total} limit={runs.data.limit} offset={runs.data.offset} onChange={setOffset} />
                </>
            )}

            <ConfirmDialog
                open={confirmDelete}
                title="Delete workflow"
                message={`Delete workflow "${name}"? Its run history is kept.`}
                confirmLabel="Delete"
                danger
                busy={busy}
                onConfirm={executeDelete}
                onCancel={() => setConfirmDelete(false)}
            />
        </div>
    );
}
