import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RunDialog from "../components/RunDialog.jsx";

const csv = (name = "orders.csv") => new File(["a,b\n1,2\n"], name, { type: "text/csv" });

function show(onSubmit = vi.fn().mockResolvedValue(undefined)) {
    const onClose = vi.fn();
    render(<RunDialog title="Run pipe" onSubmit={onSubmit} onClose={onClose} />);
    return { onSubmit, onClose };
}

test("starts with defaults", async () => {
    const { onSubmit, onClose } = show();
    await userEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(onSubmit).toHaveBeenCalledWith({ max_concurrency: 4, inputs: [] });
    expect(onClose).toHaveBeenCalled();
});

test("sends the chosen file's name and text", async () => {
    const { onSubmit } = show();
    await userEvent.upload(screen.getByLabelText(/input files/i), csv());
    expect(await screen.findByText("orders.csv")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(onSubmit).toHaveBeenCalledWith({
        max_concurrency: 4,
        inputs: [{ name: "orders.csv", content: "a,b\n1,2\n" }],
    });
});

test("an unsafe file name blocks the run", async () => {
    show();
    await userEvent.upload(screen.getByLabelText(/input files/i), csv("bad name.csv"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/use letters/);
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
});

test("concurrency must be 1 to 8", async () => {
    show();
    const box = screen.getByLabelText(/max concurrency/i);
    await userEvent.clear(box);
    await userEvent.type(box, "9");
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
});

test("an API error stays inside the dialog and the dialog stays open", async () => {
    const { onClose } = show(vi.fn().mockRejectedValue(new Error("3 runs are already active.")));
    await userEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(await screen.findByText(/3 runs are already active/)).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Start run" })).toBeEnabled();
});