import { useState } from "react";
import { api } from "../api/client.js";
import RerunDialog from "./RerunDialog.jsx";

/**
 * The ONLY place that starts a Re-run. Every page uses this, so the dialog,
 * the required-input check and the API call cannot differ between pages.
 */
export default function RerunAction({ run, disabled = false, onStarted }) {
    const [open, setOpen] = useState(false);
    if (run.status === "RUNNING") return null;
    return (
        <>
            <button disabled={disabled} onClick={() => setOpen(true)}>Re-run</button>
            {open && (
                <RerunDialog
                    runId={run.run_id}
                    onClose={() => setOpen(false)}
                    onSubmit={async (body) => onStarted(await api.rerunRun(run.run_id, body))}
                />
            )}
        </>
    );
}