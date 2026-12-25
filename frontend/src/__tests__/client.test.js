import { ApiError, api } from "../api/client.js";

const reply = (body, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => vi.unstubAllGlobals());

test("network failure becomes a friendly error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
    await expect(api.listRuns()).rejects.toMatchObject({ status: 0, message: /Cannot reach/ });
});

test.each([
    [{ detail: "too late" }, 409, "too late"],
    [{ detail: { errors: ["bad yaml", "worse"] } }, 422, "bad yaml; worse"],
    [{ detail: [{ msg: "field required" }] }, 422, "field required"],
    [{}, 500, "Request failed (500)"],
])("reads error shape %#", async (body, status, expected) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(body, status)));
    const error = await api.getRun("x").catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(status);
    expect(error.message).toBe(expected);
});

test("204 returns null", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    expect(await api.deleteWorkflow("w1")).toBeNull();
});

test("builds URLs and skips empty filters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);
    await api.listRuns({ status: "FAILED", workflow: "", limit: 20, offset: 0 });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/runs?status=FAILED&limit=20&offset=0");
});

test("startRun posts to the workflow's runs endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply({ run_id: "r9", status: "RUNNING" }, 202));
    vi.stubGlobal("fetch", fetchMock);
    await api.startRun("w1");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/workflows/w1/runs");
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
});

test.each([502, 503, 504])("a proxy error %i is reported as API unreachable", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad Gateway", { status })));
    await expect(api.listRuns()).rejects.toMatchObject({ status: 0, message: /Cannot reach/ });
});