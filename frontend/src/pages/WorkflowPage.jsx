import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import Pagination from "../components/Pagination.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";
import RerunAction from "../components/RerunAction.jsx";
import { inputLabel } from "../utils/inputs.js";
import WorkflowRunDialog from "../components/WorkflowRunDialog.jsx";

const PAGE_SIZE = 20;

export default function WorkflowPage() {
    const { workflowId } = useParams();
    const navigate = useNavigate();
    const [offset, setOffset] = useState(0);
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [showRun, setShowRun] = useState(false);

    const wf = useApi(() => api.getWorkflow(workflowId), [workflowId], { refreshMs: 3000 });
    const name = wf.data?.name;
    // Runs are fetched only once we know the workflow's name.
    const runs = useApi(
        () => (name ? api.listRuns({ workflow: name, limit: PAGE_SIZE, offset }) : Promise.resolve(null)),
        [name, offset],
        { refreshMs: 3000 },
    );
    const limits = useApi(() => api.limits(), [], { refreshMs: 3000 });

    function refreshAll() {
        wf.reload();
        runs.reload();
        limits.reload();
    }

    // One wrapper for every button: disable, call, show result or error, refresh.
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
            setActionError(e); // e.g. "3 runs are already active"
        } finally {
            setBusy(false);
        }
    }

    const started = (r) => ({ text: `Started run ${r.run_id}.`, runId: r.run_id });

    async function remove() {
        if (!window.confirm(`Delete workflow "${name}"? Its run history is kept.`)) return;
        setBusy(true);
        try {
            await api.deleteWorkflow(workflowId);
            navigate("/workflows");
        } catch (e) {
            setActionError(e);
            setBusy(false);
        }
    }

    if (wf.loading && !wf.data) return <Loading />;
    if (!wf.data) return <ErrorBox error={wf.error} onRetry={wf.reload} />;
    const w = wf.data;

    return (
        <div>
            <div className="page-head">
                <h1>{w.name}</h1>
                <div className="actions">
                    <button disabled={busy} onClick={() => setShowRun(true)}>Run</button>
                    <Link className="btn" to={`/workflows/${workflowId}/edit`}>Edit YAML</Link>
                    <button disabled={busy || w.has_running_run} onClick={remove}
                        title={w.has_running_run ? "A run is active" : ""}>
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

            <p className="stats">
                <strong>{w.active_runs} running now</strong>
                {w.crashed_runs > 0 && <> · <span className="badge badge-crashed">{w.crashed_runs} engine not responding</span></>}
                {" "}· {w.total_runs} runs total
                {limits.data && <> · {limits.data.active_runs} of {limits.data.max_active_runs} run slots in use (shared by all workflows)</>}
            </p>
            {w.inputs?.length > 0 && (
                <p className="muted">Needs: {w.inputs.map(inputLabel).join("; ")}</p>
            )}

            {notice && (
                <div className="notice">
                    {notice.text} {notice.runId && <Link to={`/runs/${notice.runId}`}>Open it</Link>}
                </div>
            )}
            <ErrorBox error={actionError} />
            <ErrorBox error={wf.error} />
            <ErrorBox error={runs.error} onRetry={runs.reload} />

            <h2>Runs of this workflow</h2>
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
                                    <button disabled={busy}
                                        onClick={() => act(() => api.cancelRun(r.run_id), () => ({ text: `Cancel requested for ${r.run_id}.` }))}>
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
            <p><Link to={`/runs?workflow=${encodeURIComponent(w.name)}`}>View in the global Runs list</Link></p>

        </div>
    );
}