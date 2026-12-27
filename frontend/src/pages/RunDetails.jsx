import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client.js";
import ErrorBox from "../components/ErrorBox.jsx";
import JobGraph from "../components/JobGraph.jsx";
import JobPanel from "../components/JobPanel.jsx";
import Loading from "../components/Loading.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import Timeline from "../components/Timeline.jsx";
import { useApi } from "../hooks/useApi.js";
import { formatDuration, formatTime } from "../utils/format.js";

function RunDetailsInner({ runId }) {
    const navigate = useNavigate();
    const [params, setParams] = useSearchParams();
    const selected = params.get("job");
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState(null);
    const [actionError, setActionError] = useState(null);

    const { data: run, error, loading, reload } = useApi(
        () => api.getRun(runId),
        [runId],
        { refreshMs: 2000, pollWhile: (r) => r.status === "RUNNING" },
    );

    function selectJob(id) {
        const next = new URLSearchParams(params);
        if (id && id !== selected) next.set("job", id);
        else next.delete("job"); // clicking the selected job closes the panel
        setParams(next);
    }

    // One wrapper for Cancel and Recover: confirm, call, show the API's message, refresh.
    async function act(call, confirmText) {
        if (!window.confirm(confirmText)) return;
        setBusy(true);
        setNotice(null);
        setActionError(null);
        try {
            const result = await call();
            setNotice(result.message);
            reload(); // also restarts polling
        } catch (e) {
            setActionError(e); // e.g. "too late to cancel"
        } finally {
            setBusy(false);
        }
    }

    async function rerun() {
        setBusy(true);
        setNotice(null);
        setActionError(null);
        try {
            const started = await api.rerunRun(runId);
            navigate(`/runs/${started.run_id}`); // a NEW run: never reuses the old one
        } catch (e) {
            setActionError(e);
            setBusy(false);
        }
    }

    if (loading && !run) return <Loading />;
    if (!run) {
        return (
            <div>
                <ErrorBox error={error} onRetry={reload} />
                <Link to="/runs">Back to runs</Link>
            </div>
        );
    }

    const unknown = run.jobs.filter((j) => j.failure_kind === "UNKNOWN_OUTCOME");
    const job = selected ? run.jobs.find((j) => j.job_id === selected) : null;
    const waitingForStop = run.status === "RUNNING" && run.cancel_requested && !run.looks_crashed;

    return (
        <div>
            <div className="page-head">
                <h1>Run {run.run_id}</h1>
                <div className="actions">
                    {run.can_cancel && (
                        <button disabled={busy}
                            onClick={() => act(() => api.cancelRun(runId), "Cancel this run? Running containers will be stopped.")}>
                            Cancel
                        </button>
                    )}
                    {run.can_recover && (
                        <button className="btn" disabled={busy}
                            onClick={() => act(() => api.recoverRun(runId), "Recover this run? Finished jobs are adopted, not rerun.")}>
                            Recover
                        </button>
                    )}
                    {run.status !== "RUNNING" && (
                        <button disabled={busy} onClick={rerun}>Re-run</button>
                    )}
                </div>
            </div>

            <p className="stats">
                <Link to={`/runs?workflow=${encodeURIComponent(run.workflow_name)}`}>{run.workflow_name}</Link>{" "}
                <StatusBadge status={run.status} /> · started {formatTime(run.created_at)}
                {run.finished_at && <> · finished {formatTime(run.finished_at)}</>} · {formatDuration(run.duration_seconds)}
                {" "}· concurrency {run.max_concurrency}
            </p>

            {run.looks_crashed && (
                <div className="banner banner-warn" role="alert">
                    <strong>Engine not responding.</strong> The process running this workflow stopped.
                    {run.can_recover ? " Press Recover to continue: finished jobs are adopted, not rerun." : ""}
                </div>
            )}
            {waitingForStop && (
                <div className="banner" role="status">Cancel requested. Waiting for containers to stop…</div>
            )}
            {unknown.length > 0 && (
                <div className="banner banner-warn" role="alert">
                    <strong>Outcome unknown for: {unknown.map((j) => j.job_id).join(", ")}.</strong>{" "}
                    The engine crashed and found no evidence of whether they finished. Check their side
                    effects manually before re-running.
                </div>
            )}
            {notice && <div className="notice">{notice}</div>}
            <ErrorBox error={actionError} />
            <ErrorBox error={error} />

            <h2>Jobs</h2>
            <JobGraph jobs={run.jobs} selected={selected} onSelect={selectJob} />

            <h2>Timeline</h2>
            <Timeline jobs={run.jobs} now={Date.now()} />

            {selected && !job && <p className="error">This run has no job named "{selected}".</p>}
            {job && <JobPanel key={job.job_id} runId={runId} job={job} />}
            {!selected && <p className="muted">Click a job to see its attempts and output.</p>}
        </div>
    );
}

// Keyed by run id: after Re-run the page starts fresh instead of flashing the old run.
export default function RunDetails() {
    const { runId } = useParams();
    return <RunDetailsInner key={runId} runId={runId} />;
}