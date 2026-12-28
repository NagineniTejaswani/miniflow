import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, CheckCircle2, Cpu, RefreshCw, Server, ShieldAlert } from "lucide-react";
import { api } from "../api/client.js";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";

export default function EngineStatus() {
    const { settings } = useSettings();
    const refreshMs = settings.pollingIntervalMs > 0 ? settings.pollingIntervalMs : 0;

    const health = useApi(() => api.health(), [], { refreshMs });
    const limits = useApi(() => api.limits(), [], { refreshMs });
    const dashboard = useApi(() => api.dashboard(), [], { refreshMs });

    const active = limits.data?.active_runs ?? 0;
    const max = limits.data?.max_active_runs ?? 0;
    const pct = max > 0 ? Math.min(100, Math.round((active / max) * 100)) : 0;
    const attention = dashboard.data?.needs_attention ?? [];

    function reloadAll() {
        health.reload();
        limits.reload();
        dashboard.reload();
    }

    return (
        <div>
            <div className="page-head">
                <div>
                    <h1>Engine Status</h1>
                    <p className="page-subtitle">Live API reachability, global run concurrency slots, and recovery alerts.</p>
                </div>
                <button type="button" className="btn-secondary" onClick={reloadAll}>
                    <RefreshCw size={14} aria-hidden="true" />
                    Refresh
                </button>
            </div>

            <ErrorBox error={health.error} onRetry={health.reload} />
            <ErrorBox error={limits.error} onRetry={limits.reload} />

            <div className="cards" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
                <div className="card">
                    <div className="card-top">
                        <span className="card-label">API Server</span>
                        <Server size={16} aria-hidden="true" />
                    </div>
                    {health.loading && !health.data ? (
                        <Loading label="Checking…" />
                    ) : health.data?.status === "ok" ? (
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <CheckCircle2 size={20} color="#10b981" aria-hidden="true" />
                            <span className="card-value" style={{ fontSize: 20 }}>Healthy</span>
                        </div>
                    ) : (
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <ShieldAlert size={20} color="#ef4444" aria-hidden="true" />
                            <span className="card-value" style={{ fontSize: 20 }}>Unreachable</span>
                        </div>
                    )}
                    <span className="muted text-xs">Backed by <code className="mono">GET /api/health</code></span>
                </div>

                <div className="card">
                    <div className="card-top">
                        <span className="card-label">Global Run Slots</span>
                        <Cpu size={16} aria-hidden="true" />
                    </div>
                    {limits.loading && !limits.data ? (
                        <Loading label="Loading…" />
                    ) : limits.data ? (
                        <>
                            <div className="card-value mono" style={{ fontSize: 24 }}>
                                {active} <span className="muted" style={{ fontSize: 16 }}>/ {max}</span>
                            </div>
                            <div className="slots-bar" aria-hidden="true">
                                <div className="slots-bar-fill" style={{ width: `${pct}%` }} />
                            </div>
                            <span className="muted text-xs">Active runs shared across all workflows</span>
                        </>
                    ) : (
                        <span className="muted text-xs">Unavailable</span>
                    )}
                </div>

                <div className="card">
                    <div className="card-top">
                        <span className="card-label">Runs Needing Recovery / Review</span>
                        <AlertTriangle size={16} aria-hidden="true" />
                    </div>
                    <div className="card-value mono" style={{ fontSize: 24 }}>{attention.length}</div>
                    <span className="muted text-xs">Crashed engines or unknown job outcomes</span>
                </div>
            </div>

            {attention.length > 0 && (
                <section className="attention-panel">
                    <div className="attention-title">
                        <AlertTriangle size={16} aria-hidden="true" />
                        <span>Runs requiring attention</span>
                    </div>
                    <ul className="attention">
                        {attention.map((item) => (
                            <li className="attention-item" key={item.run.run_id}>
                                <div>
                                    <Link className="mono" to={`/runs/${item.run.run_id}`}>{item.run.run_id}</Link>
                                    <span> ({item.run.workflow_name}): {item.reason}</span>
                                </div>
                                <Link className="btn-secondary btn-sm" to={`/runs/${item.run.run_id}`}>
                                    Inspect <ArrowRight size={13} aria-hidden="true" />
                                </Link>
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            <section className="surface-card">
                <h2>Engine Limits (Read-only)</h2>
                <div className="kv-grid" style={{ gridTemplateColumns: "220px 1fr", gap: "8px 16px" }}>
                    <span className="kv-key">Max active runs (global)</span>
                    <span className="kv-val mono">{limits.data ? limits.data.max_active_runs : "—"}</span>

                    <span className="kv-key">Max concurrency per run</span>
                    <span className="kv-val mono">1 – 8 jobs</span>

                    <span className="kv-key">Stored log cap per stream</span>
                    <span className="kv-val mono">64 KB (65,536 chars)</span>

                    <span className="kv-key">Max workflow YAML size</span>
                    <span className="kv-val mono">250 KB (256,000 chars)</span>
                </div>
            </section>
        </div>
    );
}
