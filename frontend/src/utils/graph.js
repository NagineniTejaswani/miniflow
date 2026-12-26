/**
 * Level of a job = length of the longest chain of `needs` before it.
 * Level 0 has no needs. Jobs on the same level don't depend on each other.
 * jobs: [{ id, needs: [...] }]  ->  [[jobs at level 0], [jobs at level 1], ...]
 */
export function computeLayers(jobs) {
    const needs = new Map(jobs.map((j) => [j.id, j.needs]));
    const depth = new Map();
    const visiting = new Set();

    function depthOf(id) {
        if (depth.has(id)) return depth.get(id);
        if (visiting.has(id) || !needs.has(id)) return 0; // cycle or unknown job: never loop forever
        visiting.add(id);
        const deps = needs.get(id);
        const d = deps.length ? 1 + Math.max(...deps.map(depthOf)) : 0;
        visiting.delete(id);
        depth.set(id, d);
        return d;
    }

    const layers = [];
    for (const job of jobs) {
        const d = depthOf(job.id);
        (layers[d] ||= []).push(job);
    }
    return layers.map((layer) => layer || []);
}