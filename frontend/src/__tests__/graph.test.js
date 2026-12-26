import { computeLayers } from "../utils/graph.js";

const job = (id, needs = []) => ({ id, needs });
const ids = (layers) => layers.map((l) => l.map((j) => j.id).sort());

test("diamond has three levels", () => {
    const jobs = [job("prepare"), job("a", ["prepare"]), job("b", ["prepare"]), job("report", ["a", "b"])];
    expect(ids(computeLayers(jobs))).toEqual([["prepare"], ["a", "b"], ["report"]]);
});

test("a job sits below its deepest dependency", () => {
    const jobs = [job("a"), job("b", ["a"]), job("c", ["b"]), job("d", ["a", "c"])];
    expect(ids(computeLayers(jobs))).toEqual([["a"], ["b"], ["c"], ["d"]]);
});

test("independent jobs share level 1", () => {
    expect(ids(computeLayers([job("x"), job("y")]))).toEqual([["x", "y"]]);
});

test("a cycle or unknown dependency never loops forever", () => {
    expect(computeLayers([job("a", ["b"]), job("b", ["a"])]).flat()).toHaveLength(2);
    expect(computeLayers([job("a", ["ghost"])]).flat()).toHaveLength(1);
});

test("a 1000-job chain works", () => {
    const jobs = Array.from({ length: 1000 }, (_, i) => job(`j${i}`, i ? [`j${i - 1}`] : []));
    expect(computeLayers(jobs)).toHaveLength(1000);
});