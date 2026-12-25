import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";

vi.mock("../api/client.js", () => ({
    api: {
        dashboard: vi.fn().mockResolvedValue({ totals: {}, running: 0, failed_last_24h: 0, recent: [], needs_attention: [] }),
    },
}));

test("navigation shows all three sections", async () => {
    render(<MemoryRouter><App /></MemoryRouter>);
    for (const name of ["Dashboard", "Workflows", "Runs"]) {
        expect(screen.getByRole("link", { name })).toBeInTheDocument();
    }
    expect(await screen.findByText(/no runs yet/i)).toBeInTheDocument();
});

test("unknown URLs show a not-found page", () => {
    render(<MemoryRouter initialEntries={["/nowhere"]}><App /></MemoryRouter>);
    expect(screen.getByText(/page not found/i)).toBeInTheDocument();
});