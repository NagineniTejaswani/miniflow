import { Link, useParams } from "react-router-dom";
import { api } from "../api/client.js";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { useApi } from "../hooks/useApi.js";

export function EditorPlaceholder() {
    return (
        <div>
            <h1>Workflow editor</h1>
            <p className="muted">Coming in Phase 4: YAML editor, validation and templates.</p>
            <Link to="/workflows">Back to workflows</Link>
        </div>
    );
}

export function RunPlaceholder() {
    const { runId } = useParams();
    const { data, error } = useApi(() => api.getRun(runId), [runId], { refreshMs: 2000 });
    return (
        <div>
            <h1>Run {runId}</h1>
            <ErrorBox error={error} />
            {!data && !error && <Loading />}
            {data && (
                <p>
                    {data.workflow_name} <StatusBadge status={data.status} />
                </p>
            )}
            <p className="muted">Coming in Phase 5: job graph, attempts, logs, Cancel and Recover.</p>
        </div>
    );
}

export function NotFound() {
    return (
        <div>
            <h1>Page not found</h1>
            <Link to="/">Go to the dashboard</Link>
        </div>
    );
}