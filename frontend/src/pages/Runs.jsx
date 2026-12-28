import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Search } from "lucide-react";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import Pagination from "../components/Pagination.jsx";
import RerunAction from "../components/RerunAction.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";

const STATUSES = ["RUNNING", "SUCCESS", "FAILED", "CANCELLED"];
const PAGE_SIZE = 20;

export default function Runs() {
    const navigate = useNavigate();
    const { settings } = useSettings();
    const [params, setParams] = useSearchParams();
    const status = params.get("status") ?? "";
    const workflow = params.get("workflow") ?? "";
    const [offset, setOffset] = useState(0);
    const [search, setSearch] = useState("");

    const names = useApi(() => api.workflowNames(), []);
    const { data, error, loading, reload } = useApi(
        () => api.listRuns({ status, workflow, limit: PAGE_SIZE, offset }),
        [status, workflow, offset],
        { refreshMs: settings.pollingIntervalMs },
    );

    function setFilter(key, value) {
        const next = new URLSearchParams(params);
        if (value) next.set(key, value);
        else next.delete(key);
        setParams(next);
        setOffset(0);
    }

    const options = names.data ?? [];
    const nameOptions = workflow && !options.includes(workflow) ? [workflow, ...options] : options;

    const visibleRuns = useMemo(() => {
        if (!data) return [];
        const q = search.trim().toLowerCase();
        if (!q) return data.items;
        return data.items.filter(
            (r) => r.run_id.toLowerCase().includes(q) || r.workflow_name.toLowerCase().includes(q),
        );
    }, [data, search]);

    return (
        <div>
            <div className="page-head">
                <div>
                    <h1>Runs</h1>
                    <p className="page-subtitle">Inspect workflow executions, statuses, and durations.</p>
                </div>
            </div>

            <div className="toolbar">
                <div className="filters">
                    <div className="search-input-wrap">
                        <Search size={14} aria-hidden="true" />
                        <input
                            type="search"
                            aria-label="Search runs on this page"
                            placeholder="Filter current page by run ID or workflow…"
                            value={search}
                            onChange={(e) => setSearch(e.target.value)}
                        />
                    </div>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                        <span className="muted text-xs">Status</span>
                        <select aria-label="Status" value={status} onChange={(e) => setFilter("status", e.target.value)}>
                            <option value="">All</option>
                            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                        </select>
                    </label>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                        <span className="muted text-xs">Workflow</span>
                        <select aria-label="Workflow" value={workflow} onChange={(e) => setFilter("workflow", e.target.value)}>
                            <option value="">All</option>
                            {nameOptions.map((n) => <option key={n} value={n}>{n}</option>)}
                        </select>
                    </label>
                </div>
            </div>

            <ErrorBox error={error} onRetry={reload} />
            {loading && !data && <Loading />}
            {data && visibleRuns.length === 0 && <EmptyState title="No runs match" />}
            {data && visibleRuns.length > 0 && (
                <>
                    <RunsTable
                        runs={visibleRuns}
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
