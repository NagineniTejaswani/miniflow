import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client.js";
import Dashboard from "../pages/Dashboard.jsx";
import { run } from "../test/fixtures.js";

vi.mock("../api/client.js", () => ({ api: { dashboard: vi.fn() } }));

const show = () => render(<MemoryRouter><Dashboard /></MemoryRouter>);
const empty = { totals: {}, running: 0, failed_last_24h: 0, recent: [], needs_attention: [] };

test("empty install invites you to create a workflow", async () => {
    api.dashboard.mockResolvedValue(empty);
    show();
    expect(await screen.findByText(/create your first workflow/i)).toBeInTheDocument();
});

test("shows counts, attention items and recent runs", async () => {
    api.dashboard.mockResolvedValue({
        totals: { SUCCESS: 2, FAILED: 1, RUNNING: 1 },
        running: 1,
        failed_last_24h: 1,
        recent: [run({ run_id: "recent1" })],
        needs_attention: [{ run: run({ run_id: "dead", status: "RUNNING" }), reason: "Engine not responding. Use Recover." }],
    });
    show();
    expect(await screen.findByText(/Engine not responding/)).toBeInTheDocument();
    expect(within(screen.getByTestId("card-running")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByTestId("card-total")).getByText("4")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "dead" })).toHaveAttribute("href", "/runs/dead");
    expect(screen.getByRole("link", { name: "recent1" })).toBeInTheDocument();
});

test("explains when the API is unreachable", async () => {
    api.dashboard.mockRejectedValue(new Error("Cannot reach the MiniFlow API."));
    show();
    expect(await screen.findByText(/Cannot reach the MiniFlow API/)).toBeInTheDocument();
});