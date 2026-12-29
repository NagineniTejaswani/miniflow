import { INITIAL_RUNS, INITIAL_WORKFLOWS } from "./mockData.js";

const clone = (value) => JSON.parse(JSON.stringify(value));

// Lightweight client-side YAML parser for demo validation and graph preview.
function parseWorkflowYaml(yamlText) {
    if (!yamlText || !yamlText.trim()) {
        return { valid: false, errors: ["Workflow YAML cannot be empty."], jobs: [], inputs: [] };
    }

    const lines = yamlText.replace(/\r\n/g, "\n").split("\n");
    let name = null;
    const jobs = [];
    let inJobs = false;
    let currentJob = null;
    let inNeeds = false;

    for (const raw of lines) {
        const line = raw.replace(/#.*$/, "");
        if (!line.trim()) continue;

        const topMatch = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
        if (topMatch) {
            const [, key, rest] = topMatch;
            inNeeds = false;
            currentJob = null;
            if (key === "name") {
                name = rest.trim().replace(/^["']|["']$/g, "");
                inJobs = false;
            } else if (key === "jobs") {
                inJobs = true;
            } else {
                inJobs = false;
            }
            continue;
        }

        if (!inJobs) continue;

        const jobMatch = line.match(/^ {2}([A-Za-z0-9_-]+):\s*$/);
        if (jobMatch) {
            currentJob = { id: jobMatch[1], image: "alpine:3.20", needs: [], max_attempts: 1 };
            jobs.push(currentJob);
            inNeeds = false;
            continue;
        }

        if (!currentJob) continue;

        const propMatch = line.match(/^ {4}([A-Za-z0-9_-]+):\s*(.*)$/);
        if (propMatch) {
            const [, key, rest] = propMatch;
            inNeeds = false;
            if (key === "image" && rest.trim()) {
                currentJob.image = rest.trim().replace(/^["']|["']$/g, "");
            } else if (key === "needs") {
                const inline = rest.trim();
                if (inline.startsWith("[") && inline.endsWith("]")) {
                    currentJob.needs = inline
                        .slice(1, -1)
                        .split(",")
                        .map((s) => s.trim().replace(/^["']|["']$/g, ""))
                        .filter(Boolean);
                } else if (!inline) {
                    inNeeds = true;
                }
            }
            continue;
        }

        const listItem = line.match(/^ {6}-\s*(.+)$/);
        if (listItem && inNeeds) {
            currentJob.needs.push(listItem[1].trim().replace(/^["']|["']$/g, ""));
        }

        const retryMax = line.match(/^ {6}max_attempts:\s*(\d+)/);
        if (retryMax) {
            currentJob.max_attempts = Number(retryMax[1]);
        }
    }

    const errors = [];
    if (!name) errors.push("Missing top-level 'name' field.");
    if (jobs.length === 0) errors.push("Workflow must define at least one job under 'jobs:'.");

    const ids = new Set(jobs.map((j) => j.id));
    for (const j of jobs) {
        for (const dep of j.needs) {
            if (!ids.has(dep)) errors.push(`Job '${j.id}' depends on unknown job '${dep}'.`);
        }
    }

    if (errors.length > 0) {
        return { valid: false, name: name || null, jobs, errors, inputs: [] };
    }
    return { valid: true, name, jobs, errors: [], inputs: [] };
}

export function createMockApi(ApiError) {
    let workflows = clone(INITIAL_WORKFLOWS);
    let runs = clone(INITIAL_RUNS);
    let seq = 1;
    const MAX_ACTIVE_RUNS = 3;

    function summarizeRun(r) {
        return {
            run_id: r.run_id,
            workflow_name: r.workflow_name,
            status: r.status,
            created_at: r.created_at,
            finished_at: r.finished_at,
            duration_seconds: r.duration_seconds,
            looks_crashed: r.looks_crashed,
            cancel_requested: r.cancel_requested,
            can_cancel: r.can_cancel,
            can_recover: r.can_recover,
        };
    }

    function summarizeWorkflow(wf) {
        const wfRuns = runs.filter((r) => r.workflow_name === wf.name);
        const latest = wfRuns[0] || null;
        return {
            workflow_id: wf.workflow_id,
            name: wf.name,
            job_count: wf.job_count,
            created_at: wf.created_at,
            updated_at: wf.updated_at,
            last_run_id: latest ? latest.run_id : null,
            last_run_status: latest ? latest.status : null,
            has_running_run: wfRuns.some((r) => r.status === "RUNNING"),
            active_runs: wfRuns.filter((r) => r.status === "RUNNING" && !r.looks_crashed).length,
            crashed_runs: wfRuns.filter((r) => r.status === "RUNNING" && r.looks_crashed).length,
            total_runs: wfRuns.length,
            inputs: clone(wf.inputs || []),
        };
    }

    return {
        async health() {
            return { status: "ok" };
        },

        async limits() {
            const active = runs.filter((r) => r.status === "RUNNING" && !r.looks_crashed).length;
            return { max_active_runs: MAX_ACTIVE_RUNS, active_runs: active };
        },

        async dashboard() {
            const totals = { SUCCESS: 0, RUNNING: 0, FAILED: 0, CANCELLED: 0 };
            for (const r of runs) {
                totals[r.status] = (totals[r.status] || 0) + 1;
            }
            const attention = runs
                .filter((r) => r.looks_crashed)
                .map((r) => ({
                    run: summarizeRun(r),
                    reason: "Engine not responding. Use Recover.",
                }));
            return {
                totals,
                running: totals.RUNNING,
                failed_last_24h: totals.FAILED,
                recent: runs.slice(0, 5).map(summarizeRun),
                needs_attention: attention,
            };
        },

        async listRuns(params = {}) {
            let items = runs;
            if (params.status) items = items.filter((r) => r.status === params.status);
            if (params.workflow) items = items.filter((r) => r.workflow_name === params.workflow);
            const limit = Number(params.limit || 50);
            const offset = Number(params.offset || 0);
            return {
                items: items.slice(offset, offset + limit).map(summarizeRun),
                total: items.length,
                limit,
                offset,
            };
        },

        async getRun(runId) {
            const r = runs.find((item) => item.run_id === runId);
            if (!r) throw new ApiError(404, `Unknown run: ${runId}`);
            const jobCounts = {};
            for (const j of r.jobs) {
                jobCounts[j.state] = (jobCounts[j.state] || 0) + 1;
            }
            return {
                ...summarizeRun(r),
                max_concurrency: r.max_concurrency,
                job_counts: jobCounts,
                jobs: clone(r.jobs),
                inputs: clone(r.inputs || []),
            };
        },

        async getAttempts(runId, jobId) {
            const r = runs.find((item) => item.run_id === runId);
            if (!r) throw new ApiError(404, `Unknown run: ${runId}`);
            if (!r.jobs.some((j) => j.job_id === jobId)) {
                throw new ApiError(404, `Unknown job '${jobId}' in run ${runId}`);
            }
            return clone(r.attempts[jobId] || []);
        },

        async runInputs(runId) {
            const r = runs.find((item) => item.run_id === runId);
            if (!r) throw new ApiError(404, `Unknown run: ${runId}`);
            return {
                values: clone(r.stored_inputs?.values || {}),
                extras: clone(r.stored_inputs?.extras || []),
                declared: clone(r.inputs || []),
                workflow_name: r.workflow_name,
                max_concurrency: r.max_concurrency,
            };
        },

        async listWorkflows() {
            return workflows.map(summarizeWorkflow);
        },

        async workflowNames() {
            return workflows.map((w) => w.name);
        },

        async getWorkflow(id) {
            const wf = workflows.find((w) => w.workflow_id === id);
            if (!wf) throw new ApiError(404, `Unknown workflow: ${id}`);
            return {
                ...summarizeWorkflow(wf),
                yaml: wf.yaml,
            };
        },

        async validate(yaml) {
            return parseWorkflowYaml(yaml);
        },

        async createWorkflow(yaml) {
            const parsed = parseWorkflowYaml(yaml);
            if (!parsed.valid) {
                throw new ApiError(422, parsed.errors.join("; "), parsed.errors);
            }
            if (workflows.some((w) => w.name === parsed.name)) {
                throw new ApiError(409, `Workflow '${parsed.name}' already exists.`);
            }
            const now = new Date().toISOString();
            const wf = {
                workflow_id: `wf-demo-${seq++}`,
                name: parsed.name,
                yaml,
                job_count: parsed.jobs.length,
                created_at: now,
                updated_at: now,
                inputs: [],
            };
            workflows.unshift(wf);
            return { ...summarizeWorkflow(wf), yaml };
        },

        async updateWorkflow(id, yaml) {
            const wf = workflows.find((w) => w.workflow_id === id);
            if (!wf) throw new ApiError(404, `Unknown workflow: ${id}`);
            const parsed = parseWorkflowYaml(yaml);
            if (!parsed.valid) {
                throw new ApiError(422, parsed.errors.join("; "), parsed.errors);
            }
            wf.name = parsed.name;
            wf.yaml = yaml;
            wf.job_count = parsed.jobs.length;
            wf.updated_at = new Date().toISOString();
            return { ...summarizeWorkflow(wf), yaml };
        },

        async deleteWorkflow(id) {
            workflows = workflows.filter((w) => w.workflow_id !== id);
            return null;
        },

        async startRun(workflowId, body = {}) {
            const wf = workflows.find((w) => w.workflow_id === workflowId);
            if (!wf) throw new ApiError(404, `Unknown workflow: ${workflowId}`);
            const parsed = parseWorkflowYaml(wf.yaml);
            const now = new Date().toISOString();
            const runId = `demo-run-${String(seq++).padStart(3, "0")}`;
            const jobs = parsed.jobs.map((j) => ({
                job_id: j.id,
                state: "SUCCESS",
                needs: j.needs,
                image: j.image,
                attempts: 1,
                started_at: now,
                finished_at: now,
                duration_seconds: 1,
                message: "simulated ok",
                failure_kind: null,
            }));
            const attempts = {};
            for (const j of parsed.jobs) {
                attempts[j.id] = [
                    {
                        attempt_no: 1,
                        status: "SUCCESS",
                        exit_code: 0,
                        failure_kind: null,
                        message: "simulated ok",
                        stdout: `[Simulated Demo] Executed ${j.id} using ${j.image}\n`,
                        stderr: "",
                        started_at: now,
                        finished_at: now,
                        duration_seconds: 1,
                    },
                ];
            }
            runs.unshift({
                run_id: runId,
                workflow_name: wf.name,
                status: "SUCCESS",
                created_at: now,
                finished_at: now,
                duration_seconds: Math.max(1, jobs.length),
                looks_crashed: false,
                cancel_requested: false,
                can_cancel: false,
                can_recover: false,
                max_concurrency: body.max_concurrency || 4,
                inputs: clone(wf.inputs || []),
                stored_inputs: { values: {}, extras: [] },
                jobs,
                attempts,
            });
            return { run_id: runId, status: "SUCCESS" };
        },

        async rerunRun(runId, body = {}) {
            const prev = runs.find((r) => r.run_id === runId);
            if (!prev) throw new ApiError(404, `Unknown run: ${runId}`);
            const wf = workflows.find((w) => w.name === prev.workflow_name);
            if (!wf) throw new ApiError(404, `Unknown workflow: ${prev.workflow_name}`);
            return this.startRun(wf.workflow_id, body);
        },

        async cancelRun(runId) {
            const r = runs.find((item) => item.run_id === runId);
            if (!r) throw new ApiError(404, `Unknown run: ${runId}`);
            r.status = "CANCELLED";
            r.can_cancel = false;
            r.cancel_requested = true;
            r.finished_at = new Date().toISOString();
            for (const j of r.jobs) {
                if (j.state === "RUNNING" || j.state === "PENDING") {
                    j.state = "CANCELLED";
                    j.message = "cancelled in simulated demo";
                }
            }
            return { ok: true, message: "Run cancelled (simulated).", run_id: runId };
        },

        async recoverRun(runId) {
            const r = runs.find((item) => item.run_id === runId);
            if (!r) throw new ApiError(404, `Unknown run: ${runId}`);
            r.status = "SUCCESS";
            r.looks_crashed = false;
            r.can_recover = false;
            r.finished_at = new Date().toISOString();
            for (const j of r.jobs) {
                if (j.state === "RUNNING" || j.state === "PENDING") {
                    j.state = "SUCCESS";
                    j.message = "recovered (simulated)";
                }
            }
            return { ok: true, message: "Run recovered (simulated).", run_id: runId };
        },
    };
}
