import { Link } from "react-router-dom";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";

function Card({ id, label, value }) {
    return (
        <div className="card" data-testid={`card-${id}`}>
            <div className="card-value">{value}</div>
            <div className="card-label">{label}</div>
        </div>
    );
}

export default function Dashboard() {
    const { data, error, loading, reload } = useApi(() => api.dashboard(), [], { refreshMs: 3000 });

    if (loading && !data) return <Loading />;
    if (!data) return <ErrorBox error={error} onRetry={reload} />;

    const total = Object.values(data.totals).reduce((sum, n) => sum + n, 0);

    return (
        <div>
            <h1>Dashboard</h1>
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
                        <Card id="running" label="Running" value={data.running} />
                        <Card id="failed" label="Failed (24h)" value={data.failed_last_24h} />
                        <Card id="success" label="Succeeded" value={data.totals.SUCCESS ?? 0} />
                        <Card id="total" label="Total runs" value={total} />
                    </div>

                    {data.needs_attention.length > 0 && (
                        <section>
                            <h2>Needs attention</h2>
                            <ul className="attention">
                                {data.needs_attention.map((item) => (
                                    <li key={item.run.run_id}>
                                        <Link to={`/runs/${item.run.run_id}`}>{item.run.run_id}</Link>
                                        <span> ({item.run.workflow_name}): {item.reason}</span>
                                    </li>
                                ))}
                            </ul>
                        </section>
                    )}

                    <section>
                        <h2>Recent runs</h2>
                        <RunsTable runs={data.recent} />
                    </section>
                </>
            )}
        </div>
    );
}