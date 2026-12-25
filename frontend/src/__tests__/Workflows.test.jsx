import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client.js";
import Workflows from "../pages/Workflows.jsx";
import { workflow } from "../test/fixtures.js";

vi.mock("../api/client.js", () => ({
    api: { listWorkflows: vi.fn(), startRun: vi.fn(), deleteWorkflow: vi.fn() },
}));

function show() {
    render(
        <MemoryRouter initialEntries={["/workflows"]}>
            <Routes>
                <Route path="/workflows" element={<Workflows />} />
                <Route path="/runs/:runId" element={<p>RUN PAGE</p>} />
            </Routes>
        </MemoryRouter>,
    );
}

afterEach(() => vi.restoreAllMocks());

test("shows the API's message when the run cap is reached", async () => {
    api.listWorkflows.mockResolvedValue([workflow()]);
    api.startRun.mockRejectedValue(new Error("3 runs are already active."));
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Run" }));
    expect(await screen.findByText(/3 runs are already active/)).toBeInTheDocument();
});

test("Delete asks for confirmation first", async () => {
    api.listWorkflows.mockResolvedValue([workflow()]);
    api.deleteWorkflow.mockResolvedValue(null);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(api.deleteWorkflow).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.deleteWorkflow).toHaveBeenCalledWith("w1");
});

test("Delete is disabled while a run is active", async () => {
    api.listWorkflows.mockResolvedValue([workflow({ has_running_run: true })]);
    show();
    expect(await screen.findByRole("button", { name: "Delete" })).toBeDisabled();
});

test("empty list explains what to do", async () => {
    api.listWorkflows.mockResolvedValue([]);
    show();
    expect(await screen.findByText(/no workflows yet/i)).toBeInTheDocument();
});

test("Run starts a run, stays on the page and refreshes the counts", async () => {
    api.listWorkflows.mockResolvedValue([workflow()]);
    api.startRun.mockResolvedValue({ run_id: "new1", status: "RUNNING" });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Run" }));
    expect(api.startRun).toHaveBeenCalledWith("w1");
    expect(await screen.findByText(/started a run of "pipe"/i)).toBeInTheDocument();
    expect(screen.queryByText("RUN PAGE")).not.toBeInTheDocument();
    expect(api.listWorkflows).toHaveBeenCalledTimes(2);          // reloaded
});

test("shows how many runs of each workflow are active", async () => {
    api.listWorkflows.mockResolvedValue([
        workflow({ active_runs: 2, total_runs: 7 }),
        workflow({ workflow_id: "w2", name: "orders", crashed_runs: 1 }),
    ]);
    show();
    expect(await screen.findByText("2 running")).toBeInTheDocument();
    expect(screen.getByText("1 not responding")).toBeInTheDocument();
});