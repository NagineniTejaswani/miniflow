import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Clock, Container, Search, Terminal, WrapText, X } from "lucide-react";
import { api } from "../api/client.js";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";
import { formatDuration, formatTime } from "../utils/format.js";
import ErrorBox from "./ErrorBox.jsx";
import Loading from "./Loading.jsx";
import StatusBadge from "./StatusBadge.jsx";

const LOG_LIMIT = 65536; // must match the engine's stored-log cap (limitation L7)

const NEVER_RAN = {
    SKIPPED: "Never ran: a job it depends on failed or was skipped.",
    CANCELLED: "Never ran: the run was cancelled before this job started.",
    PENDING: "Waiting for the jobs it needs to finish.",
};

function highlightMatch(line, query) {
    if (!query) return line;
    const idx = line.toLowerCase().indexOf(query.toLowerCase());
    if (idx === -1) return line;
    const before = line.slice(0, idx);
    const match = line.slice(idx, idx + query.length);
    const after = line.slice(idx + query.length);
    return (
        <>
            {before}
            <mark className="log-highlight">{match}</mark>
            {after}
        </>
    );
}

function AttemptLogs({ attempt, streamFilter, search, showTimestamps, lineWrap, liveFollow }) {
    const viewerRef = useRef(null);

    const lines = useMemo(() => {
        const out = [];
        if ((streamFilter === "all" || streamFilter === "stdout") && attempt.stdout) {
            for (const text of attempt.stdout.split("\n")) {
                out.push({ stream: "stdout", text });
            }
        }
        if ((streamFilter === "all" || streamFilter === "stderr") && attempt.stderr) {
            for (const text of attempt.stderr.split("\n")) {
                out.push({ stream: "stderr", text });
            }
        }
        return out;
    }, [attempt.stdout, attempt.stderr, streamFilter]);

    const q = search.trim().toLowerCase();
    const filtered = useMemo(() => {
        if (!q) return lines;
        return lines.filter((l) => l.text.toLowerCase().includes(q));
    }, [lines, q]);

    useEffect(() => {
        if (liveFollow && viewerRef.current) {
            viewerRef.current.scrollTop = viewerRef.current.scrollHeight;
        }
    }, [filtered.length, liveFollow]);

    const truncated =
        (attempt.stdout?.length ?? 0) >= LOG_LIMIT || (attempt.stderr?.length ?? 0) >= LOG_LIMIT;

    return (
        <div>
            {showTimestamps && (
                <div className="muted text-xs mono" style={{ marginBottom: 6 }}>
                    Started: {formatTime(attempt.started_at)}
                    {attempt.finished_at && <> · Finished: {formatTime(attempt.finished_at)}</>}
                </div>
            )}

            {lines.length === 0 ? (
                <p className="muted text-xs" style={{ margin: "6px 0" }}>
                    (no {streamFilter === "all" ? "output" : streamFilter})
                </p>
            ) : filtered.length === 0 ? (
                <p className="muted text-xs" style={{ margin: "6px 0" }}>
                    No log lines match "{search}".
                </p>
            ) : (
                <div
                    ref={viewerRef}
                    className={`log-viewer ${lineWrap ? "" : "nowrap"}`}
                    role="region"
                    aria-label={`Attempt ${attempt.attempt_no} logs`}
                >
                    {filtered.map((line, i) => (
                        <div key={i} className={`log-line log-line-${line.stream}`}>
                            <span className="log-line-num">{i + 1}</span>
                            <span className="log-line-text">{highlightMatch(line.text, search.trim())}</span>
                        </div>
                    ))}
                </div>
            )}

            {truncated && (
                <p className="muted text-xs" style={{ marginTop: 6, display: "flex", alignItems: "center", gap: 6 }}>
                    <AlertTriangle size={13} color="#f59e0b" aria-hidden="true" />
                    Output may be truncated: only the first 64 KB is stored per stream.
                </p>
            )}
        </div>
    );
}

export default function JobPanel({ runId, job, onSelectJob, onClose }) {
    const { settings } = useSettings();
    const isActive = job.state === "RUNNING" || job.state === "RETRYING";

    const attempts = useApi(
        () => (job.attempts > 0 ? api.getAttempts(runId, job.job_id) : Promise.resolve([])),
        [runId, job.job_id, job.state, job.attempts],
        { refreshMs: isActive && settings.pollingIntervalMs > 0 ? settings.pollingIntervalMs : 0 },
    );
    const rows = attempts.data ?? [];

    const [selectedAttempt, setSelectedAttempt] = useState(null);
    const [streamFilter, setStreamFilter] = useState("all");
    const [search, setSearch] = useState("");
    const [showTimestamps, setShowTimestamps] = useState(settings.logShowTimestamps);
    const [lineWrap, setLineWrap] = useState(settings.logLineWrap);
    const [liveFollow, setLiveFollow] = useState(settings.logLiveFollow);

    const activeAttempt =
        rows.find((a) => a.attempt_no === selectedAttempt) ?? rows[rows.length - 1] ?? null;

    return (
        <aside className="panel" aria-label={`Job ${job.job_id}`}>
            <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 10 }}>
                <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <h2 style={{ margin: 0 }}>{job.job_id}</h2>
                        <StatusBadge status={job.state} />
                    </div>
                </div>
                {onClose && (
                    <button type="button" className="btn-ghost btn-sm" aria-label="Close job panel" onClick={onClose}>
                        <X size={15} aria-hidden="true" />
                    </button>
                )}
            </div>

            <div className="panel-section" style={{ borderTop: "none", paddingTop: 0 }}>
                <h3 className="panel-section-title">Overview</h3>
                <div className="kv-grid">
                    <span className="kv-key">Duration</span>
                    <span className="kv-val mono">{formatDuration(job.duration_seconds)}</span>

                    <span className="kv-key">Image</span>
                    <span className="kv-val mono" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Container size={13} aria-hidden="true" />
                        {job.image ?? "?"}
                    </span>

                    <span className="kv-key">Dependencies</span>
                    <span className="kv-val">
                        {job.needs.length > 0 ? (
                            <span style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
                                {job.needs.map((dep) => (
                                    <button
                                        key={dep}
                                        type="button"
                                        className="btn-secondary btn-sm"
                                        onClick={() => onSelectJob && onSelectJob(dep)}
                                    >
                                        {dep}
                                    </button>
                                ))}
                            </span>
                        ) : (
                            <span className="muted">none</span>
                        )}
                    </span>
                </div>
            </div>

            {(job.message && job.state !== "SUCCESS") || job.failure_kind ? (
                <div className="panel-section">
                    <h3 className="panel-section-title">Status & Failure</h3>
                    <div className={job.state === "FAILED" ? "error" : "banner"} style={{ marginBottom: 0 }}>
                        <div>
                            {job.failure_kind && <div className="mono text-xs">{job.failure_kind}</div>}
                            {job.message && <div>Last message: {job.message}</div>}
                        </div>
                    </div>
                </div>
            ) : null}

            {job.attempts === 0 && (
                <div className="panel-section">
                    <h3 className="panel-section-title">Execution</h3>
                    <p className="muted" style={{ margin: 0 }}>{NEVER_RAN[job.state] ?? "No attempts yet."}</p>
                </div>
            )}

            <ErrorBox error={attempts.error} onRetry={attempts.reload} />
            {attempts.loading && !attempts.data && job.attempts > 0 && <Loading />}

            {rows.length > 0 && (
                <>
                    <div className="panel-section">
                        <h3 className="panel-section-title">Execution attempts ({rows.length})</h3>
                        <div className="table-wrap">
                            <table className="table" style={{ fontSize: 12 }}>
                                <thead>
                                    <tr>
                                        <th>#</th>
                                        <th>Status</th>
                                        <th>Exit</th>
                                        <th>Duration</th>
                                        <th>Kind</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {rows.map((a) => {
                                        const isCurrent = activeAttempt?.attempt_no === a.attempt_no;
                                        return (
                                            <tr
                                                key={a.attempt_no}
                                                onClick={() => setSelectedAttempt(a.attempt_no)}
                                                style={{
                                                    cursor: "pointer",
                                                    background: isCurrent ? "var(--accent-soft)" : undefined,
                                                }}
                                            >
                                                <td className="mono">{a.attempt_no}</td>
                                                <td><StatusBadge status={a.status} /></td>
                                                <td className="mono">{a.exit_code ?? "—"}</td>
                                                <td className="mono">{formatDuration(a.duration_seconds)}</td>
                                                <td className="muted">{a.failure_kind ?? "—"}</td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>

                    {activeAttempt && (
                        <div className="panel-section">
                            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
                                <h3 className="panel-section-title" style={{ margin: 0, display: "flex", alignItems: "center", gap: 6 }}>
                                    <Terminal size={13} aria-hidden="true" />
                                    Attempt {activeAttempt.attempt_no} logs
                                </h3>
                            </div>

                            <div className="log-toolbar">
                                <div className="filter-pills" role="group" aria-label="Log stream filter">
                                    {["all", "stdout", "stderr"].map((s) => (
                                        <button
                                            key={s}
                                            type="button"
                                            className={`filter-pill ${streamFilter === s ? "active" : ""}`}
                                            onClick={() => setStreamFilter(s)}
                                        >
                                            {s}
                                        </button>
                                    ))}
                                </div>
                                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                                    <button
                                        type="button"
                                        className={`filter-pill ${showTimestamps ? "active" : ""}`}
                                        onClick={() => setShowTimestamps((v) => !v)}
                                        title="Toggle attempt timestamps"
                                    >
                                        <Clock size={11} aria-hidden="true" /> Time
                                    </button>
                                    <button
                                        type="button"
                                        className={`filter-pill ${lineWrap ? "active" : ""}`}
                                        onClick={() => setLineWrap((v) => !v)}
                                        title="Toggle line wrap"
                                    >
                                        <WrapText size={11} aria-hidden="true" /> Wrap
                                    </button>
                                    <button
                                        type="button"
                                        className={`filter-pill ${liveFollow ? "active" : ""}`}
                                        onClick={() => setLiveFollow((v) => !v)}
                                        title="Auto-scroll to latest output"
                                    >
                                        Follow
                                    </button>
                                </div>
                            </div>

                            <div className="search-input-wrap" style={{ width: "100%", marginBottom: 8 }}>
                                <Search size={13} aria-hidden="true" />
                                <input
                                    type="search"
                                    style={{ width: "100%" }}
                                    aria-label="Search logs"
                                    placeholder="Search in logs…"
                                    value={search}
                                    onChange={(e) => setSearch(e.target.value)}
                                />
                            </div>

                            <AttemptLogs
                                attempt={activeAttempt}
                                streamFilter={streamFilter}
                                search={search}
                                showTimestamps={showTimestamps}
                                lineWrap={lineWrap}
                                liveFollow={liveFollow}
                            />
                        </div>
                    )}
                </>
            )}
        </aside>
    );
}
