import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client.js";
import WorkflowPage from "../pages/WorkflowPage.jsx";
import { run, workflow } from "../test/fixtures.js";

vi.mock("../api/client.js", () => ({
    api: {
        getWorkflow: vi.fn(), listRuns: vi.fn(), limits: vi.fn(), startRun: vi.fn(),
        cancelRun: vi.fn(), rerunRun: vi.fn(), deleteWorkflow: vi.fn(), runInputs: vi.fn()
    },
}));

const spec = (o = {}) => ({
    id: "f",
    type: "file",
    filename: "f.txt",
    required: true,
    description: "",
    accept: [],
    max_files: 10,
    default: null,
    ...o,
});

const page = (items) => ({ items, total: items.length, limit: 20, offset: 0 });

beforeEach(() => {
    api.getWorkflow.mockResolvedValue({ ...workflow({ active_runs: 2, total_runs: 3 }), yaml: "" });
    api.limits.mockResolvedValue({ max_active_runs: 3, active_runs: 2 });
    api.listRuns.mockResolvedValue(page([
        run({ run_id: "live", status: "RUNNING", can_cancel: true }),
        run({ run_id: "old", status: "FAILED" }),
    ]));
    api.runInputs.mockResolvedValue({
        values: {},
        extras: [],
        declared: [],
        workflow_name: "pipe",
        max_concurrency: 4,
    });
});

function show() {
    render(
        <MemoryRouter initialEntries={["/workflows/w1"]}>
            <Routes>
                <Route path="/workflows/:workflowId" element={<WorkflowPage />} />
                <Route path="/workflows" element={<p>WORKFLOWS LIST</p>} />
            </Routes>
        </MemoryRouter>,
    );
}

afterEach(() => vi.restoreAllMocks());

test("shows this workflow's counts, slots and only its runs", async () => {
    show();
    expect(await screen.findByText("2 running now")).toBeInTheDocument();
    expect(screen.getByText(/2 of 3 run slots in use/)).toBeInTheDocument();
    expect(api.listRuns).toHaveBeenCalledWith(expect.objectContaining({ workflow: "pipe" }));
    expect(await screen.findByRole("link", { name: "live" })).toBeInTheDocument();
});

test("Cancel appears only for runs the API says can be cancelled", async () => {
    show();
    await screen.findByRole("link", { name: "live" });
    expect(screen.getAllByRole("button", { name: "Cancel" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Re-run" })).toHaveLength(1); // only the finished one
});

test("Run opens the dialog, starts the run, stays on the page and reloads", async () => {
    api.startRun.mockResolvedValue({ run_id: "new1", status: "RUNNING" });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Run" }));
    await userEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(api.startRun).toHaveBeenCalledWith("w1", { max_concurrency: 4, inputs: [], values: {} });
    expect(await screen.findByText(/started run new1/i)).toBeInTheDocument();
    expect(api.getWorkflow).toHaveBeenCalledTimes(2);
});

test("the slots-full message appears in the dialog, which stays open", async () => {
    api.startRun.mockRejectedValue(new Error("3 runs are already active."));
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Run" }));
    await userEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(await screen.findByText(/3 runs are already active/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
});

test("Cancel and Re-run call the API for that run", async () => {
    api.cancelRun.mockResolvedValue({ ok: true });
    api.rerunRun.mockResolvedValue({ run_id: "again", status: "RUNNING" });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(api.cancelRun).toHaveBeenCalledWith("live");
    await userEvent.click(screen.getByRole("button", { name: "Re-run" }));
    await userEvent.click(await screen.findByRole("button", { name: "Start run" }));
    expect(api.rerunRun).toHaveBeenCalledWith("old", {
        max_concurrency: 4,
        inputs: [],
        values: {},
        reuse_from: "old",
    });
});

test("unknown workflow shows the API error", async () => {
    api.getWorkflow.mockRejectedValue(new Error("Unknown workflow: w1"));
    show();
    expect(await screen.findByText(/Unknown workflow/)).toBeInTheDocument();
});

// WorkflowPage.test.jsx
test("the workflow page's Run dialog shows the same declared inputs", async () => {
    api.getWorkflow.mockResolvedValue({
        ...workflow({ inputs: [spec({ id: "notes", filename: "notes.txt", accept: [".txt"] })] }), yaml: ""
    });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Run" }));
    expect(screen.getByLabelText("Input notes")).toBeInTheDocument();
    expect(screen.getByText(/still needed: notes/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
});