import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client.js";
import RunDetails from "../pages/RunDetails.jsx";
import { attempt, jobView, runDetail } from "../test/fixtures.js";

vi.mock("../api/client.js", () => ({
    api: {
        getRun: vi.fn(),
        getAttempts: vi.fn(),
        cancelRun: vi.fn(),
        recoverRun: vi.fn(),
        rerunRun: vi.fn(),
        runInputs: vi.fn(),
    },
}));

const JOBS = [
    jobView({ job_id: "prepare" }),
    jobView({ job_id: "flaky", needs: ["prepare"], state: "FAILED", attempts: 3, message: "exit code 1", failure_kind: "EXIT_CODE" }),
    jobView({ job_id: "report", needs: ["flaky"], state: "SKIPPED", attempts: 0, started_at: null, finished_at: null, duration_seconds: null, message: null }),
];

function show(path = "/runs/r1") {
    render(
        <MemoryRouter initialEntries={[path]}>
            <Routes>
                <Route path="/runs/:runId" element={<RunDetails />} />
                <Route path="/runs" element={<p>RUNS LIST</p>} />
            </Routes>
        </MemoryRouter>,
    );
}
const node = (name) => screen.getByRole("button", { name: new RegExp(`^${name}`) });

beforeEach(() => {
    api.getRun.mockResolvedValue(runDetail({ status: "FAILED", jobs: JOBS }));
    api.getAttempts.mockResolvedValue([attempt()]);
    api.runInputs.mockResolvedValue({
        values: {},
        extras: [],
        declared: [],
        workflow_name: "pipe",
        max_concurrency: 4,
    });
});
afterEach(() => vi.restoreAllMocks());

test("shows the run, every job with its state and attempt count", async () => {
    show();
    expect(await screen.findByRole("heading", { name: "Run r1" })).toBeInTheDocument();
    expect(node("prepare")).toHaveTextContent("SUCCESS");
    expect(node("flaky")).toHaveTextContent("3 attempts");
    expect(node("report")).toHaveTextContent("SKIPPED");
    expect(screen.getByLabelText("Timeline")).toHaveTextContent("Not started: report");
});

test("clicking a job shows each attempt's output and puts the job in the URL", async () => {
    api.getAttempts.mockResolvedValue([
        attempt({ attempt_no: 1, status: "FAILED", exit_code: 1, failure_kind: "EXIT_CODE", stdout: "try one", stderr: "boom" }),
        attempt({ attempt_no: 2, stdout: "try two" }),
    ]);
    show();
    await screen.findByRole("heading", { name: "Run r1" });
    await userEvent.click(node("flaky"));
    expect(await screen.findByText("try two")).toBeInTheDocument();
    const panel = screen.getByLabelText("Job flaky");
    await userEvent.click(within(panel).getByRole("row", { name: /^1\b/ }));
    expect(await screen.findByText("boom")).toBeInTheDocument();
    expect(screen.getByText("try one")).toBeInTheDocument();
    expect(api.getAttempts).toHaveBeenCalledWith("r1", "flaky");
    expect(node("flaky")).toHaveAttribute("aria-pressed", "true");
    expect(within(panel).getByText("alpine:3.20")).toBeInTheDocument();
});

test("a job in the URL is preselected", async () => {
    show("/runs/r1?job=flaky");
    expect(await screen.findByLabelText("Job flaky")).toBeInTheDocument();
    expect(api.getAttempts).toHaveBeenCalledWith("r1", "flaky");
});

test("a job that never ran explains why and fetches nothing", async () => {
    show("/runs/r1?job=report");
    expect(await screen.findByText(/never ran: a job it depends on failed/i)).toBeInTheDocument();
    expect(api.getAttempts).not.toHaveBeenCalledWith("r1", "report");
});

test("an unknown job in the URL is reported", async () => {
    show("/runs/r1?job=ghost");
    expect(await screen.findByText(/no job named "ghost"/i)).toBeInTheDocument();
});

test("a log at the storage cap carries a truncation note", async () => {
    api.getAttempts.mockResolvedValue([attempt({ stdout: "x".repeat(65536) })]);
    show("/runs/r1?job=prepare");
    expect(await screen.findByText(/may be truncated/i)).toBeInTheDocument();
});

test("a live run offers Cancel only (the API says so), and confirms first", async () => {
    api.getRun.mockResolvedValue(runDetail({
        status: "RUNNING", can_cancel: true, finished_at: null,
        jobs: [jobView({ state: "RUNNING", finished_at: null })]
    }));
    api.cancelRun.mockResolvedValue({ ok: true, message: "Cancel requested. The engine will stop the jobs shortly." });
    show();
    const cancel = await screen.findByRole("button", { name: "Cancel" });
    expect(screen.queryByRole("button", { name: "Recover" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Re-run" })).not.toBeInTheDocument();
    await userEvent.click(cancel);
    const dialog = screen.getByRole("dialog", { name: "Cancel run" });
    expect(api.cancelRun).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(api.cancelRun).not.toHaveBeenCalled();
    await userEvent.click(cancel);
    await userEvent.click(within(screen.getByRole("dialog", { name: "Cancel run" })).getByRole("button", { name: "Cancel run" }));
    expect(api.cancelRun).toHaveBeenCalledWith("r1");
    expect(await screen.findByText(/cancel requested/i)).toBeInTheDocument();
    expect(api.getRun).toHaveBeenCalledTimes(2); // reloaded
});

test("a cancel the API refuses is shown as an error", async () => {
    api.getRun.mockResolvedValue(runDetail({ status: "RUNNING", can_cancel: true, jobs: [jobView({ state: "RUNNING" })] }));
    api.cancelRun.mockRejectedValue(new Error("The run finished just now; too late to cancel."));
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    await userEvent.click(within(screen.getByRole("dialog", { name: "Cancel run" })).getByRole("button", { name: "Cancel run" }));
    expect(await screen.findByText(/too late to cancel/)).toBeInTheDocument();
});

test("a pending cancel shows a waiting banner", async () => {
    api.getRun.mockResolvedValue(runDetail({
        status: "RUNNING", cancel_requested: true, can_cancel: false,
        jobs: [jobView({ state: "RUNNING" })]
    }));
    show();
    expect(await screen.findByText(/cancel requested\. waiting for containers/i)).toBeInTheDocument();
});

test("a crashed run shows the banner and Recover, not Cancel", async () => {
    api.getRun.mockResolvedValue(runDetail({
        status: "RUNNING", looks_crashed: true, can_recover: true,
        can_cancel: false, jobs: [jobView({ state: "RUNNING" })]
    }));
    api.recoverRun.mockResolvedValue({ ok: true, message: "Recovery started." });
    show();
    expect(await screen.findByText(/engine not responding/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Recover" }));
    await userEvent.click(within(screen.getByRole("dialog", { name: "Recover run" })).getByRole("button", { name: "Recover" }));
    expect(api.recoverRun).toHaveBeenCalledWith("r1");
    expect(await screen.findByText("Recovery started.")).toBeInTheDocument();
});

test("an unknown outcome gets a manual-check warning", async () => {
    api.getRun.mockResolvedValue(runDetail({
        status: "FAILED", jobs: [
            jobView({ job_id: "charge", state: "FAILED", failure_kind: "UNKNOWN_OUTCOME", message: "unknown" })]
    }));
    show();
    expect(await screen.findByText(/outcome unknown for: charge/i)).toBeInTheDocument();
    expect(screen.getByText(/check their side effects manually/i)).toBeInTheDocument();
});

test("Re-run starts a NEW run and opens it", async () => {
    api.getRun.mockImplementation((id) =>
        Promise.resolve(
            runDetail({
                run_id: id,
                status: id === "r2" ? "RUNNING" : "FAILED",
                jobs: JOBS,
            }),
        ),
    );
    api.rerunRun.mockResolvedValue({ run_id: "r2", status: "RUNNING" });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Re-run" }));
    await userEvent.click(await screen.findByRole("button", { name: "Start run" }));
    expect(api.rerunRun).toHaveBeenCalledWith("r1", {
        max_concurrency: 4,
        inputs: [],
        values: {},
        reuse_from: "r1",
    });
    await screen.findByRole("heading", { name: "Run r2" });
    expect(api.getRun).toHaveBeenCalledWith("r2");
});

test("an unknown run shows the API error and a way back", async () => {
    api.getRun.mockRejectedValue(new Error("Unknown run: r1"));
    show();
    expect(await screen.findByText("Unknown run: r1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /back to runs/i })).toBeInTheDocument();
});