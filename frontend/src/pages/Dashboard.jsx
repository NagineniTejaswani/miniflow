import { Link } from "react-router-dom";
import { Activity, AlertOctagon, AlertTriangle, ArrowRight, CheckCircle2, Layers } from "lucide-react";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";

function Card({ id, label, value, icon: Icon, accent }) {
    return (
        <div className={`card card-accent-${accent}`} data-testid={`card-${id}`}>
            <div className="card-top">
                <span className="card-label">{label}</span>
                <Icon size={16} aria-hidden="true" />
            </div>
            <div className="card-value">{value}</div>
        </div>
    );
}

export default function Dashboard() {
    const { settings } = useSettings();
    const { data, error, loading, reload } = useApi(() => api.dashboard(), [], {
        refreshMs: settings.pollingIntervalMs,
    });

    if (loading && !data) return <Loading />;
    if (!data) return <ErrorBox error={error} onRetry={reload} />;

    const total = Object.values(data.totals).reduce((sum, n) => sum + n, 0);

    return (
        <div>
            <div className="page-head">
                <div>
                    <h1>Dashboard</h1>
                    <p className="page-subtitle">Live orchestration overview and recent workflow executions.</p>
                </div>
            </div>
            <ErrorBox error={error} />

            {total === 0 ? (
                <EmptyState title="No runs yet">
                    <p>
                        <Link to="/workflows">Create your first workflow</Link> and run it.
                    </p>
                </EmptyState>
            ) : (
                <>
                    <div className="cards">
                        <Card id="running" label="Running" value={data.running} icon={Activity} accent="running" />
                        <Card id="failed" label="Failed (24h)" value={data.failed_last_24h} icon={AlertOctagon} accent="failed" />
                        <Card id="success" label="Succeeded" value={data.totals.SUCCESS ?? 0} icon={CheckCircle2} accent="success" />
                        <Card id="total" label="Total runs" value={total} icon={Layers} accent="total" />
                    </div>

                    {data.needs_attention.length > 0 && (
                        <section className="attention-panel" aria-label="Needs attention">
                            <div className="attention-title">
                                <AlertTriangle size={16} aria-hidden="true" />
                                <span>Needs attention ({data.needs_attention.length})</span>
                            </div>
                            <ul className="attention">
                                {data.needs_attention.map((item) => (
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

                    <section className="section-block">
                        <div className="section-head">
                            <h2 style={{ margin: 0 }}>Recent runs</h2>
                            <Link className="text-xs" to="/runs">View all runs</Link>
                        </div>
                        <RunsTable runs={data.recent} />
                    </section>
                </>
            )}
        </div>
    );
}
