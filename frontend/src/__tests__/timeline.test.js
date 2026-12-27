import { computeTimeline } from "../utils/timeline.js";

const job = (job_id, s, e, state = "SUCCESS") => ({
    job_id, state,
    started_at: s === null ? null : new Date(s).toISOString(),
    finished_at: e === null ? null : new Date(e).toISOString(),
});

test("parallel jobs overlap, and bars are positioned by time", () => {
    const { rows, totalMs } = computeTimeline([
        job("prepare", 0, 1000), job("a", 1000, 3000), job("b", 1000, 3000), job("report", 3000, 4000),
    ]);
    expect(totalMs).toBe(4000);
    const a = rows.find((r) => r.job_id === "a");
    const b = rows.find((r) => r.job_id === "b");
    expect(a.left).toBe(25);
    expect(a.width).toBe(50);
    expect(a.left).toBe(b.left);
    expect(a.width).toBe(b.width);
});

test("a running job ends at 'now'", () => {
    const { rows } = computeTimeline([job("a", 0, null, "RUNNING")], 5000);
    expect(rows[0].durationMs).toBe(5000);
});

test("jobs that never started are listed separately", () => {
    const { rows, notStarted } = computeTimeline([job("a", 0, 1000), job("report", null, null, "SKIPPED")]);
    expect(rows.map((r) => r.job_id)).toEqual(["a"]);
    expect(notStarted).toEqual(["report"]);
});

test("empty and instant jobs do not break the maths", () => {
    expect(computeTimeline([]).rows).toEqual([]);
    const { rows } = computeTimeline([job("a", 100, 100)]);
    expect(rows[0].width).toBeGreaterThanOrEqual(1);
    expect(rows[0].left + rows[0].width).toBeLessThanOrEqual(100);
});