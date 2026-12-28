import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import Pagination from "../components/Pagination.jsx";
import RerunAction from "../components/RerunAction.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";

const STATUSES = ["RUNNING", "SUCCESS", "FAILED", "CANCELLED"];
const PAGE_SIZE = 20;

export default function Runs() {
    const navigate = useNavigate();
    const [params, setParams] = useSearchParams(); // filters live in the URL
    const status = params.get("status") ?? "";
    const workflow = params.get("workflow") ?? "";
    const [offset, setOffset] = useState(0);

    const names = useApi(() => api.workflowNames(), []);
    const { data, error, loading, reload } = useApi(
        () => api.listRuns({ status, workflow, limit: PAGE_SIZE, offset }),
        [status, workflow, offset],
        { refreshMs: 3000 },
    );

    function setFilter(key, value) {
        const next = new URLSearchParams(params);
        if (value) next.set(key, value);
        else next.delete(key);
        setParams(next);
        setOffset(0); // a new filter starts from page one
    }

    // Keep the selected name selectable even if it is not in the list (e.g. from a link).
    const options = names.data ?? [];
    const nameOptions = workflow && !options.includes(workflow) ? [workflow, ...options] : options;

    return (
        <div>
            <h1>Runs</h1>
            <div className="filters">
                <label>
                    Status{" "}
                    <select value={status} onChange={(e) => setFilter("status", e.target.value)}>
                        <option value="">All</option>
                        {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                </label>
                <label>
                    Workflow{" "}
                    <select value={workflow} onChange={(e) => setFilter("workflow", e.target.value)}>
                        <option value="">All</option>
                        {nameOptions.map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                </label>
            </div>

            <ErrorBox error={error} onRetry={reload} />
            {loading && !data && <Loading />}
            {data && data.items.length === 0 && <EmptyState title="No runs match" />}
            {data && data.items.length > 0 && (
                <>
                    <RunsTable
                        runs={data.items}
                        actions={(r) => (
                            <RerunAction run={r} onStarted={(s) => navigate(`/runs/${s.run_id}`)} />
                        )}
                    />
                    <Pagination total={data.total} limit={data.limit} offset={data.offset} onChange={setOffset} />
                </>
            )}
        </div>
    );
}