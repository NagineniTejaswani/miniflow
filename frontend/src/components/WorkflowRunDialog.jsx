import { api } from "../api/client.js";
import RunDialog from "./RunDialog.jsx";

/**
 * The ONE Run dialog for a saved workflow. The declared inputs always come from
 * the workflow object, so no page can forget to pass them.
 * workflow: anything with { workflow_id, name, inputs } (list item or detail).
 */
export default function WorkflowRunDialog({ workflow, onStarted, onClose }) {
    return (
        <RunDialog
            title={`Run ${workflow.name}`}
            declared={workflow.inputs ?? []}
            onClose={onClose}
            onSubmit={async (body) => {
                const started = await api.startRun(workflow.workflow_id, body);
                onStarted(started);
            }}
        />
    );
}