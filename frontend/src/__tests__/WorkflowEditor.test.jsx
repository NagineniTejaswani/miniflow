import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client.js";
import WorkflowEditor from "../pages/WorkflowEditor.jsx";
import { workflow } from "../test/fixtures.js";

vi.mock("../components/YamlEditor.jsx", () => ({
    default: ({ value, onChange, disabled }) => (
        <textarea
            aria-label="Workflow YAML"
            value={value}
            disabled={disabled}
            onChange={(e) => onChange(e.target.value)}
        />
    ),
}));

vi.mock("../api/client.js", () => ({
    api: {
        validate: vi.fn(), createWorkflow: vi.fn(), updateWorkflow: vi.fn(),
        getWorkflow: vi.fn(), startRun: vi.fn()
    },
}));

const GOOD = "name: pipe\njobs:\n  a: {image: alpine:3.20, command: [echo]}\n";
const jobs = [
    { id: "a", image: "alpine:3.20", needs: [], max_attempts: 1 },
    { id: "report", image: "alpine:3.20", needs: ["a"], max_attempts: 1 },
];

beforeEach(() => {
    api.validate.mockImplementation(async (yaml) =>
        yaml.includes("BAD")
            ? { valid: false, name: null, jobs: [], errors: ["Job 'a' needs unknown job 'ghost'"] }
            : { valid: true, name: "pipe", jobs, errors: [] });
});
afterEach(() => vi.restoreAllMocks());

function show(path = "/workflows/new") {
    render(
        <MemoryRouter initialEntries={[path]}>
            <Routes>
                <Route path="/workflows/new" element={<WorkflowEditor />} />
                <Route path="/workflows/:workflowId/edit" element={<WorkflowEditor />} />
                <Route path="/workflows/:workflowId" element={<p>WORKFLOW PAGE</p>} />
                <Route path="/workflows" element={<p>WORKFLOW LIST</p>} />
            </Routes>
        </MemoryRouter>,
    );
}

const editor = () => screen.getByLabelText("Workflow YAML");
const type = (text) => fireEvent.change(editor(), { target: { value: text } });
const save = () => screen.getByRole("button", { name: "Save" });

test("new workflow: Save needs valid YAML, then creates and opens the workflow page", async () => {
    api.createWorkflow.mockResolvedValue({ ...workflow(), workflow_id: "w9" });
    show();
    expect(save()).toBeDisabled();
    type(GOOD);
    expect(await screen.findByText(/Valid: pipe, 2 jobs/)).toBeInTheDocument();
    await userEvent.click(save());
    expect(api.createWorkflow).toHaveBeenCalledWith(GOOD);
    expect(await screen.findByText("WORKFLOW PAGE")).toBeInTheDocument();
});

test("invalid YAML shows the engine's message and blocks Save", async () => {
    show();
    type("BAD");
    expect(await screen.findByRole("alert")).toHaveTextContent(/unknown job 'ghost'/);
    expect(save()).toBeDisabled();
    expect(screen.getByText(/preview appears when the yaml is valid/i)).toBeInTheDocument();
});

test("valid YAML draws the dependency preview", async () => {
    show();
    type(GOOD);
    expect(await screen.findByText("needs: a")).toBeInTheDocument();
    expect(screen.getByText("Level 2")).toBeInTheDocument();
});

test("auto-validation waits for a pause instead of checking every keystroke", async () => {
    show();
    type("n");
    type("na");
    type("name: pipe");
    expect(api.validate).not.toHaveBeenCalled();
    await waitFor(() => expect(api.validate).toHaveBeenCalledTimes(1), { timeout: 3000 });
    expect(api.validate).toHaveBeenCalledWith("name: pipe");
});

test("the Validate button checks immediately", async () => {
    show();
    type(GOOD);
    await userEvent.click(screen.getByRole("button", { name: "Validate" }));
    await waitFor(() => expect(api.validate).toHaveBeenCalled(), { timeout: 400 });
});

test("a template fills the editor", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText(/start from template/i), "hello");
    expect(editor().value).toMatch(/name: hello/);
});

test("replacing typed text with a template asks first", async () => {
    show();
    type("my own work");
    await userEvent.selectOptions(screen.getByLabelText(/start from template/i), "hello");
    const dialog = screen.getByRole("dialog", { name: /replace yaml/i });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(editor().value).toBe("my own work");
});

test("a name clash or other save error is shown and nothing navigates", async () => {
    api.createWorkflow.mockRejectedValue(new Error("A workflow named 'pipe' already exists"));
    show();
    type(GOOD);
    await screen.findByText(/Valid: pipe/);
    await userEvent.click(save());
    expect(await screen.findByText(/already exists/)).toBeInTheDocument();
    expect(screen.queryByText("WORKFLOW PAGE")).not.toBeInTheDocument();
});

test("edit mode loads the YAML, and Save needs a change", async () => {
    api.getWorkflow.mockResolvedValue({ ...workflow(), yaml: GOOD });
    api.updateWorkflow.mockResolvedValue({ ...workflow() });
    show("/workflows/w1/edit");
    await waitFor(() => expect(editor().value).toBe(GOOD));
    await screen.findByText(/Valid: pipe/);
    expect(save()).toBeDisabled(); // nothing changed yet
    type(GOOD + "# edited\n");
    await screen.findByText(/Valid: pipe/);
    await userEvent.click(save());
    expect(api.updateWorkflow).toHaveBeenCalledWith("w1", GOOD + "# edited\n");
});

test("a workflow with a running run cannot be edited", async () => {
    api.getWorkflow.mockResolvedValue({ ...workflow({ has_running_run: true }), yaml: GOOD });
    show("/workflows/w1/edit");
    expect(await screen.findByText(/cannot be edited now/i)).toBeInTheDocument();
    expect(editor()).toBeDisabled();
    expect(save()).toBeDisabled();
});

test("Run is available only when saved, and opens the dialog", async () => {
    api.getWorkflow.mockResolvedValue({ ...workflow(), yaml: GOOD });
    show("/workflows/w1/edit");
    const run = await screen.findByRole("button", { name: "Run" });
    expect(run).toBeEnabled();
    type(GOOD + "# edit\n");
    expect(run).toBeDisabled();
    type(GOOD);
    await userEvent.click(run);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
});

test("closing the tab with unsaved changes is blocked, otherwise allowed", async () => {
    show();
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
    type(GOOD);
    const dirty = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
});

test("Close asks before discarding changes", async () => {
    show();
    type(GOOD);
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    const dialog = screen.getByRole("dialog", { name: /discard unsaved changes/i });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("WORKFLOW LIST")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /discard unsaved changes/i })).getByRole("button", { name: "Discard" }));
    expect(await screen.findByText("WORKFLOW LIST")).toBeInTheDocument();
});