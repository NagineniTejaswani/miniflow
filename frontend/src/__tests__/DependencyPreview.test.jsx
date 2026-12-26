import { render, screen } from "@testing-library/react";
import DependencyPreview from "../components/DependencyPreview.jsx";

test("shows levels, needs and retries", () => {
    const jobs = [
        { id: "prepare", image: "alpine:3.20", needs: [], max_attempts: 1 },
        { id: "a", image: "alpine:3.20", needs: ["prepare"], max_attempts: 3 },
        { id: "b", image: "alpine:3.20", needs: ["prepare"], max_attempts: 1 },
    ];
    render(<DependencyPreview jobs={jobs} />);
    expect(screen.getByText("Level 1")).toBeInTheDocument();
    expect(screen.getByText("Level 2 (independent)")).toBeInTheDocument();
    expect(screen.getAllByText("needs: prepare")).toHaveLength(2);
    expect(screen.getByText(/up to 3 attempts/)).toBeInTheDocument();
});