import { useState } from "react";
import { api } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import Pagination from "../components/Pagination.jsx";
import RunsTable from "../components/RunsTable.jsx";
import { useApi } from "../hooks/useApi.js";

const STATUSES = ["RUNNING", "SUCCESS", "FAILED", "CANCELLED"];
const PAGE_SIZE = 20;

export default function Runs() {
    const [status, setStatus] = useState("");
    const [workflow, setWorkflow] = useState("");
    const [draft, setDraft] = useState(""); // what is typed, applied on submit
    const [offset, setOffset] = useState(0);

    const { data, error, loading, reload } = useApi(
        () => api.listRuns({ status, workflow, limit: PAGE_SIZE, offset }),
        [status, workflow, offset],
        { refreshMs: 3000 },
    );

    function changeStatus(value) {
        setStatus(value);
        setOffset(0); // a new filter starts from page one
    }

    function applyWorkflow(event) {
        event.preventDefault();
        setWorkflow(draft.trim());
        setOffset(0);
    }

    return (
        <div>
            <h1>Runs</h1>
            <div className="filters">
                <label>
                    Status{" "}
                    <select value={status} onChange={(e) => changeStatus(e.target.value)}>
                        <option value="">All</option>
                        {STATUSES.map((s) => (
                            <option key={s} value={s}>{s}</option>
                        ))}
                    </select>
                </label>
                <form onSubmit={applyWorkflow}>
                    <label>
                        Workflow name (exact){" "}
                        <input value={draft} onChange={(e) => setDraft(e.target.value)} />
                    </label>
                    <button type="submit">Apply</button>
                </form>
            </div>

            <ErrorBox error={error} onRetry={reload} />
            {loading && !data && <Loading />}
            {data && data.items.length === 0 && <EmptyState title="No runs match" />}
            {data && data.items.length > 0 && (
                <>
                    <RunsTable runs={data.items} />
                    <Pagination total={data.total} limit={data.limit} offset={data.offset} onChange={setOffset} />
                </>
            )}
        </div>
    );
}