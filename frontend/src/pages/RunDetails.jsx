import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AlertTriangle, Check, Copy, RotateCcw, XCircle } from "lucide-react";
import { api } from "../api/client.js";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import JobGraph from "../components/JobGraph.jsx";
import JobPanel from "../components/JobPanel.jsx";
import Loading from "../components/Loading.jsx";
import RerunAction from "../components/RerunAction.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import Timeline from "../components/Timeline.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";
import { formatDuration, formatTime } from "../utils/format.js";

function RunDetailsInner({ runId }) {
    const navigate = useNavigate();
    const { settings } = useSettings();
    const [params, setParams] = useSearchParams();
    const selected = params.get("job");
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [confirmAction, setConfirmAction] = useState(null); // { type: "cancel" | "recover" }
    const [copied, setCopied] = useState(false);
    const [attemptsByJob, setAttemptsByJob] = useState({});
    const [now, setNow] = useState(() => Date.now());

    const { data: run, error, loading, reload } = useApi(
        () => api.getRun(runId),
        [runId],
        {
            refreshMs: settings.pollingIntervalMs > 0 ? Math.min(settings.pollingIntervalMs, 2000) : 0,
            pollWhile: (r) => r.status === "RUNNING",
        },
    );

    useEffect(() => {
        if (run?.status !== "RUNNING") return undefined;
        const id = setInterval(() => setNow(Date.now()), 1000);
        return () => clearInterval(id);
    }, [run?.status]);

    // Fetch attempt breakdowns for retried jobs so Timeline can render per-attempt segments.
    useEffect(() => {
        if (!run || typeof api.getAttempts !== "function") return;
        const retried = run.jobs.filter((j) => j.attempts > 1);
        if (retried.length === 0) return;
        let cancelled = false;
        Promise.all(
            retried.map((j) =>
                api.getAttempts(runId, j.job_id)
                    .then((rows) => [j.job_id, rows])
                    .catch(() => null),
            ),
        ).then((results) => {
            if (cancelled) return;
            const next = {};
            for (const entry of results) {
                if (entry) next[entry[0]] = entry[1];
            }
            if (Object.keys(next).length > 0) {
                setAttemptsByJob((prev) => ({ ...prev, ...next }));
            }
        });
        return () => {
            cancelled = true;
        };
    }, [run, runId]);

    function selectJob(id) {
        const next = new URLSearchParams(params);
        if (id && id !== selected) next.set("job", id);
        else next.delete("job");
        setParams(next);
    }

    async function executeConfirm() {
        if (!confirmAction) return;
        const call =
            confirmAction.type === "cancel"
                ? () => api.cancelRun(runId)
                : () => api.recoverRun(runId);

        setBusy(true);
        setNotice(null);
        setActionError(null);
        try {
            const result = await call();
            setNotice(result.message);
            setConfirmAction(null);
            reload();
        } catch (e) {
            setActionError(e);
            setConfirmAction(null);
        } finally {
            setBusy(false);
        }
    }

    function copyRunId() {
        if (navigator.clipboard?.writeText) {
            navigator.clipboard.writeText(runId).catch(() => { });
        }
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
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
            <div className="breadcrumb">
                <Link to="/runs">Runs</Link>
                <span>/</span>
                <span className="mono">{run.run_id}</span>
            </div>

            <div className="page-head">
                <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                        <h1 className="mono">Run {run.run_id}</h1>
                        <StatusBadge status={run.status} />
                        <button type="button" className="btn-ghost btn-sm" onClick={copyRunId} title="Copy run ID">
                            {copied ? <Check size={13} color="#10b981" /> : <Copy size={13} />}
                        </button>
                    </div>
                </div>

                <div className="actions">
                    {run.can_cancel && (
                        <button
                            type="button"
                            className="btn-danger"
                            disabled={busy}
                            onClick={() => setConfirmAction({ type: "cancel" })}
                        >
                            <XCircle size={14} aria-hidden="true" />
                            Cancel
                        </button>
                    )}
                    {run.can_recover && (
                        <button
                            type="button"
                            className="btn"
                            disabled={busy}
                            onClick={() => setConfirmAction({ type: "recover" })}
                        >
                            <RotateCcw size={14} aria-hidden="true" />
                            Recover
                        </button>
                    )}
                    <RerunAction
                        run={run}
                        disabled={busy}
                        onStarted={(started) => navigate(`/runs/${started.run_id}`)}
                    />
                </div>
            </div>

            <div className="stats-strip">
                <span className="stats-item">
                    Workflow:{" "}
                    <Link to={`/runs?workflow=${encodeURIComponent(run.workflow_name)}`} style={{ fontWeight: 600 }}>
                        {run.workflow_name}
                    </Link>
                </span>
                <span className="stats-item">Started {formatTime(run.created_at)}</span>
                {run.finished_at && <span className="stats-item">Finished {formatTime(run.finished_at)}</span>}
                <span className="stats-item mono">Duration {formatDuration(run.duration_seconds)}</span>
                <span className="stats-item mono">Concurrency {run.max_concurrency}</span>
                {run.job_counts && Object.keys(run.job_counts).length > 0 && (
                    <span className="stats-item" style={{ marginLeft: "auto" }}>
                        {Object.entries(run.job_counts).map(([k, v]) => (
                            <span key={k} className={`badge badge-${k.toLowerCase()}`}>{v} {k}</span>
                        ))}
                    </span>
                )}
            </div>

            {run.looks_crashed && (
                <div className="banner banner-warn" role="alert">
                    <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                        <strong>Engine not responding.</strong> The process running this workflow stopped.
                        {run.can_recover ? " Press Recover to continue: finished jobs are adopted, not rerun." : ""}
                    </div>
                </div>
            )}
            {waitingForStop && (
                <div className="banner" role="status">Cancel requested. Waiting for containers to stop…</div>
            )}
            {unknown.length > 0 && (
                <div className="banner banner-warn" role="alert">
                    <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                        <strong>Outcome unknown for: {unknown.map((j) => j.job_id).join(", ")}.</strong>{" "}
                        The engine crashed and found no evidence of whether they finished. Check their side
                        effects manually before re-running.
                    </div>
                </div>
            )}
            {notice && <div className="notice">{notice}</div>}
            <ErrorBox error={actionError} />
            <ErrorBox error={error} />

            {selected && !job && (
                <p className="error">This run has no job named "{selected}".</p>
            )}

            <div className="run-workspace">
                <div className="run-visuals">
                    <section>
                        <h2>Jobs</h2>
                        <JobGraph jobs={run.jobs} selected={selected} onSelect={selectJob} />
                    </section>

                    <section>
                        <h2>Timeline</h2>
                        <Timeline
                            jobs={run.jobs}
                            now={now}
                            selected={selected}
                            onSelect={selectJob}
                            attemptsByJob={attemptsByJob}
                        />
                    </section>
                </div>

                <div>
                    {job ? (
                        <JobPanel
                            key={job.job_id}
                            runId={runId}
                            job={job}
                            onSelectJob={selectJob}
                            onClose={() => selectJob(null)}
                        />
                    ) : (
                        <div className="panel-empty">
                            <h3 style={{ marginBottom: 6 }}>Job details</h3>
                            <p className="muted text-xs" style={{ margin: 0 }}>
                                Click a job node or timeline bar to inspect its attempts, exit codes, and logs.
                            </p>
                        </div>
                    )}
                </div>
            </div>

            <ConfirmDialog
                open={Boolean(confirmAction)}
                title={confirmAction?.type === "cancel" ? "Cancel run" : "Recover run"}
                message={
                    confirmAction?.type === "cancel"
                        ? "Cancel this run? Running containers will be stopped."
                        : "Recover this run? Finished jobs are adopted, not rerun."
                }
                confirmLabel={confirmAction?.type === "cancel" ? "Cancel run" : "Recover"}
                danger={confirmAction?.type === "cancel"}
                busy={busy}
                onConfirm={executeConfirm}
                onCancel={() => setConfirmAction(null)}
            />
        </div>
    );
}

export default function RunDetails() {
    const { runId } = useParams();
    return <RunDetailsInner key={runId} runId={runId} />;
}
