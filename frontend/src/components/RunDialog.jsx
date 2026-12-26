import { useState } from "react";
import { checkFiles, readText } from "../utils/inputs.js";

export default function RunDialog({ title, onSubmit, onClose }) {
    const [concurrency, setConcurrency] = useState(4);
    const [files, setFiles] = useState([]);
    const [problem, setProblem] = useState(null);
    const [error, setError] = useState(null);
    const [busy, setBusy] = useState(false);

    const n = Number(concurrency);
    const concurrencyOk = Number.isInteger(n) && n >= 1 && n <= 8;

    async function pick(event) {
        try {
            const loaded = [];
            for (const file of Array.from(event.target.files)) {
                loaded.push({ name: file.name, content: await readText(file) });
            }
            setFiles(loaded);
            setProblem(checkFiles(loaded));
        } catch {
            setFiles([]);
            setProblem("Could not read one of the files.");
        }
    }

    async function submit() {
        setBusy(true);
        setError(null);
        try {
            await onSubmit({ max_concurrency: n, inputs: files });
            onClose();
        } catch (e) {
            setError(e); // e.g. "3 runs are already active". The dialog stays open
            setBusy(false);
        }
    }

    return (
        <div className="overlay" onKeyDown={(e) => e.key === "Escape" && onClose()}>
            <div className="dialog" role="dialog" aria-modal="true" aria-label={title}>
                <h2>{title}</h2>

                <label className="field">
                    Max concurrency (1 to 8)
                    <input type="number" min="1" max="8" value={concurrency}
                        onChange={(e) => setConcurrency(e.target.value)} />
                </label>

                <label className="field">
                    Input files (optional, text only)
                    <input type="file" multiple onChange={pick} />
                </label>
                <p className="muted">Files are copied into this run's workspace under the same name.</p>
                {files.length > 0 && !problem && <p className="muted">{files.map((f) => f.name).join(", ")}</p>}
                {problem && <p className="error" role="alert">{problem}</p>}
                {error && <p className="error" role="alert">{error.message}</p>}

                <div className="actions">
                    <button className="btn" disabled={busy || !concurrencyOk || Boolean(problem)} onClick={submit}>
                        Start run
                    </button>
                    <button disabled={busy} onClick={onClose}>Close</button>
                </div>
            </div>
        </div>
    );
}