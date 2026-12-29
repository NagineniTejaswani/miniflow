import { createMockApi } from "../demo/mockApi.js";

export const IS_DEMO = import.meta.env.VITE_DEMO_MODE === "true";

// FastAPI sends errors in a few shapes; turn them all into one readable string.
function messageFrom(body, status) {
    const detail = body && body.detail;
    if (typeof detail === "string") return detail;
    if (detail && Array.isArray(detail.errors)) return detail.errors.join("; ");
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
    return `Request failed (${status})`;
}

// A proxy in front of a dead API answers with these instead of failing the fetch.
const API_DOWN = new Set([502, 503, 504]);
const API_DOWN_MESSAGE =
    "Cannot reach the MiniFlow API.";

async function request(method, path, body) {
    const options = { method };
    if (body !== undefined) {
        options.headers = { "Content-Type": "application/json" };
        options.body = JSON.stringify(body);
    }

    let response;
    try {
        response = await fetch(`/api${path}`, options);
    } catch {
        throw new ApiError(0, API_DOWN_MESSAGE);
    }

    if (API_DOWN.has(response.status)) throw new ApiError(0, API_DOWN_MESSAGE);

    if (response.status === 204) return null;

    let data = null;
    try {
        data = await response.json();
    } catch {
        /* body was not JSON */
    }
    if (!response.ok) throw new ApiError(response.status, messageFrom(data, response.status), errorsFrom(data));
    return data;
}

// Build "?a=1&b=2" and skip empty values.
function query(params) {
    const q = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
        if (value !== "" && value !== null && value !== undefined) q.set(key, value);
    }
    const text = q.toString();
    return text ? `?${text}` : "";
}

const liveApi = {
    dashboard: () => request("GET", "/dashboard"),
    listRuns: (params = {}) => request("GET", `/runs${query(params)}`),
    getRun: (runId) => request("GET", `/runs/${runId}`),
    getAttempts: (runId, jobId) => request("GET", `/runs/${runId}/jobs/${jobId}/attempts`),
    listWorkflows: () => request("GET", "/workflows"),
    deleteWorkflow: (id) => request("DELETE", `/workflows/${id}`),
    startRun: (workflowId, body = {}) => request("POST", `/workflows/${workflowId}/runs`, body),
    cancelRun: (runId) => request("POST", `/runs/${runId}/cancel`),
    recoverRun: (runId) => request("POST", `/runs/${runId}/recover`),
    validate: (yaml) => request("POST", "/workflows/validate", { yaml }),
    getWorkflow: (id) => request("GET", `/workflows/${id}`),
    limits: () => request("GET", "/limits"),
    health: () => request("GET", "/health"),
    workflowNames: () => request("GET", "/workflow-names"),
    createWorkflow: (yaml) => request("POST", "/workflows", { yaml }),
    updateWorkflow: (id, yaml) => request("PUT", `/workflows/${id}`, { yaml }),
    rerunRun: (runId, body) => request("POST", `/runs/${runId}/rerun`, body),
    runInputs: (runId) => request("GET", `/runs/${runId}/inputs`),
};

export class ApiError extends Error {
    constructor(status, message, errors = []) {
        super(message);
        this.status = status;
        this.errors = errors; // every problem the gate found (may be empty)
    }
}

export const api = IS_DEMO ? createMockApi(ApiError) : liveApi;

function errorsFrom(body) {
    const detail = body && body.detail;
    return detail && Array.isArray(detail.errors) ? detail.errors : [];
}