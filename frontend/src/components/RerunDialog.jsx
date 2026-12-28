import { api } from "../api/client.js";
import { useApi } from "../hooks/useApi.js";
import RunDialog from "./RunDialog.jsx";

function Shell({ children }) {
    return (
        <div className="overlay">
            <div className="dialog" role="dialog" aria-label="Re-run">{children}</div>
        </div>
    );
}

export default function RerunDialog({ runId, onSubmit, onClose }) {
    const info = useApi(() => api.runInputs(runId), [runId]);

    if (info.error && !info.data) {
        return (
            <Shell>
                <p className="error" role="alert">{info.error.message}</p>
                <button onClick={onClose}>Close</button>
            </Shell>
        );
    }
    if (!info.data) return <Shell><p className="muted">Loading…</p></Shell>;

    const d = info.data;
    return (
        <RunDialog
            title={`Re-run ${d.workflow_name}`}
            declared={d.declared}
            reuseFrom={runId}
            defaultConcurrency={d.max_concurrency}
            onSubmit={onSubmit}
            onClose={onClose}
        />
    );
}