import { api } from "../api/client.js";
import { useApi } from "../hooks/useApi.js";
import { formatDuration } from "../utils/format.js";
import ErrorBox from "./ErrorBox.jsx";
import Loading from "./Loading.jsx";
import StatusBadge from "./StatusBadge.jsx";

const LOG_LIMIT = 65536; // must match the engine's stored-log cap (limitation L7)

const NEVER_RAN = {
    SKIPPED: "Never ran: a job it depends on failed or was skipped.",
    CANCELLED: "Never ran: the run was cancelled before this job started.",
    PENDING: "Waiting for the jobs it needs to finish.",
};

function Log({ label, text }) {
    if (!text) return <p className="muted">(no {label})</p>;
    return (
        <>
            <div className="log-label">{label}</div>
            <pre className="log">{text}</pre>
            {text.length >= LOG_LIMIT && (
                <p className="muted">Output may be truncated: only the first 64 KB is stored.</p>
            )}
        </>
    );
}

export default function JobPanel({ runId, job }) {
    // Re-fetched whenever this job's state or attempt count changes (the run poll notices that).
    const attempts = useApi(
        () => (job.attempts > 0 ? api.getAttempts(runId, job.job_id) : Promise.resolve([])),
        [runId, job.job_id, job.state, job.attempts],
    );
    const rows = attempts.data ?? [];

    return (
        <section className="panel" aria-label={`Job ${job.job_id}`}>
            <h2 className="tight">
                {job.job_id} <StatusBadge status={job.state} />
            </h2>
            <p className="muted">
                image: {job.image ?? "?"} · needs: {job.needs.length ? job.needs.join(", ") : "nothing"}
            </p>
            {job.message && job.state !== "SUCCESS" && <p>Last message: {job.message}</p>}

            {job.attempts === 0 && <p>{NEVER_RAN[job.state] ?? "No attempts yet."}</p>}
            <ErrorBox error={attempts.error} onRetry={attempts.reload} />
            {attempts.loading && !attempts.data && job.attempts > 0 && <Loading />}

            {rows.length > 0 && (
                <>
                    <table className="table">
                        <thead>
                            <tr><th>#</th><th>Status</th><th>Exit code</th><th>Failure kind</th><th>Duration</th><th>Message</th></tr>
                        </thead>
                        <tbody>
                            {rows.map((a) => (
                                <tr key={a.attempt_no}>
                                    <td>{a.attempt_no}</td>
                                    <td><StatusBadge status={a.status} /></td>
                                    <td>{a.exit_code ?? "—"}</td>
                                    <td>{a.failure_kind ?? "—"}</td>
                                    <td>{formatDuration(a.duration_seconds)}</td>
                                    <td>{a.message ?? ""}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    {rows.map((a, i) => (
                        <details key={a.attempt_no} open={i === rows.length - 1}>
                            <summary>Attempt {a.attempt_no} output</summary>
                            <Log label="stdout" text={a.stdout} />
                            <Log label="stderr" text={a.stderr} />
                        </details>
                    ))}
                </>
            )}
        </section>
    );
}