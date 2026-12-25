import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client.js";
import Runs from "../pages/Runs.jsx";
import { run } from "../test/fixtures.js";

vi.mock("../api/client.js", () => ({ api: { listRuns: vi.fn(), workflowNames: vi.fn() } }));
beforeEach(() => api.workflowNames.mockResolvedValue(["pipe", "orders"]));

const page = (items, total = items.length, offset = 0) => ({ items, total, limit: 20, offset });
const show = () => render(<MemoryRouter><Runs /></MemoryRouter>);

test("lists runs and flags a crashed one", async () => {
    api.listRuns.mockResolvedValue(page([run(), run({ run_id: "dead", status: "RUNNING", looks_crashed: true })]));
    show();
    expect(await screen.findByRole("link", { name: "r1" })).toBeInTheDocument();
    expect(screen.getByText("engine not responding")).toBeInTheDocument();
});

test("changing the status filter asks the API again from page one", async () => {
    api.listRuns.mockResolvedValue(page([run()]));
    show();
    await screen.findByRole("link", { name: "r1" });
    await userEvent.selectOptions(screen.getByLabelText(/status/i), "FAILED");
    expect(api.listRuns).toHaveBeenLastCalledWith(expect.objectContaining({ status: "FAILED", offset: 0 }));
});

test("Next moves to the next page", async () => {
    api.listRuns.mockResolvedValue(page([run()], 45));
    show();
    await userEvent.click(await screen.findByRole("button", { name: /next/i }));
    expect(api.listRuns).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 20 }));
});

test("shows an empty message when nothing matches", async () => {
    api.listRuns.mockResolvedValue(page([], 0));
    show();
    expect(await screen.findByText(/no runs match/i)).toBeInTheDocument();
});

test("choosing a workflow from the dropdown filters by its name", async () => {
    api.listRuns.mockResolvedValue(page([run()]));
    show();
    await screen.findByRole("link", { name: "r1" });
    await userEvent.selectOptions(screen.getByLabelText(/workflow/i), "orders");
    expect(api.listRuns).toHaveBeenLastCalledWith(expect.objectContaining({ workflow: "orders", offset: 0 }));
});

test("a workflow from the URL is preselected", async () => {
    api.listRuns.mockResolvedValue(page([run()]));
    render(<MemoryRouter initialEntries={["/runs?workflow=pipe"]}><Runs /></MemoryRouter>);
    await screen.findByRole("link", { name: "r1" });
    expect(api.listRuns).toHaveBeenCalledWith(expect.objectContaining({ workflow: "pipe" }));
});