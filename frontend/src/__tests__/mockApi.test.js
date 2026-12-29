import { describe, expect, test } from "vitest";
import { ApiError } from "../api/client.js";
import { createMockApi } from "../demo/mockApi.js";

describe("createMockApi (demo mode)", () => {
    test("serves dashboard, workflows, runs, and attempts", async () => {
        const mock = createMockApi(ApiError);

        const health = await mock.health();
        expect(health.status).toBe("ok");

        const dash = await mock.dashboard();
        expect(dash.recent.length).toBeGreaterThan(0);
        expect(dash.needs_attention.length).toBeGreaterThan(0);

        const workflows = await mock.listWorkflows();
        expect(workflows.some((w) => w.name === "orders-pipeline")).toBe(true);

        const runs = await mock.listRuns();
        expect(runs.items.length).toBeGreaterThanOrEqual(4);

        const detail = await mock.getRun("20261229-091840-rty99x");
        expect(detail.status).toBe("FAILED");
        const attempts = await mock.getAttempts("20261229-091840-rty99x", "flaky_step");
        expect(attempts).toHaveLength(3);
    });

    test("validates YAML, starts simulated runs, and cancels/recovers runs", async () => {
        const mock = createMockApi(ApiError);

        const valid = await mock.validate("name: sample\njobs:\n  build:\n    image: alpine:3.20\n");
        expect(valid.valid).toBe(true);
        expect(valid.jobs).toHaveLength(1);

        const invalid = await mock.validate("jobs:\n  a:\n    needs: [missing]\n");
        expect(invalid.valid).toBe(false);
        expect(invalid.errors.length).toBeGreaterThan(0);

        const started = await mock.startRun("wf-hello");
        expect(started.status).toBe("SUCCESS");

        const cancelled = await mock.cancelRun("20261229-101204-par01a");
        expect(cancelled.ok).toBe(true);
        const afterCancel = await mock.getRun("20261229-101204-par01a");
        expect(afterCancel.status).toBe("CANCELLED");

        const recovered = await mock.recoverRun("20261229-083010-crsh77");
        expect(recovered.ok).toBe(true);
        const afterRecover = await mock.getRun("20261229-083010-crsh77");
        expect(afterRecover.looks_crashed).toBe(false);
    });
});
