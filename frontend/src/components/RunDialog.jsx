import { useState } from "react";
import { Play, X } from "lucide-react";
import { checkDeclared, checkFiles, readText } from "../utils/inputs.js";

async function load(fileList) {
    const out = [];
    for (const file of Array.from(fileList)) out.push({ name: file.name, content: await readText(file) });
    return out;
}

export default function RunDialog({
    title, onSubmit, onClose,
    declared = [], previous = null, reuseFrom = null, defaultConcurrency = 4,
}) {
    const [concurrency, setConcurrency] = useState(defaultConcurrency);
    const [picked, setPicked] = useState({});      // input id -> { files, text }
    const [extras, setExtras] = useState([]);
    const [error, setError] = useState(null);
    const [busy, setBusy] = useState(false);

    const n = Number(concurrency);
    const concurrencyOk = Number.isInteger(n) && n >= 1 && n <= 8;
    const problems = checkDeclared(declared, picked, previous);
    const extrasProblem = checkFiles(extras);
    const touched = (spec) => Boolean(picked[spec.id]?.files.length || picked[spec.id]?.text);
    const stillNeeded = declared.filter((s) => problems[s.id] && !touched(s));
    const blocked = Object.keys(problems).length > 0 || Boolean(extrasProblem);

    const setValue = (id, value) => setPicked((old) => ({ ...old, [id]: value }));

    async function pickFiles(spec, event) {
        try {
            setValue(spec.id, { files: await load(event.target.files), text: "" });
        } catch {
            setValue(spec.id, { files: [], text: "" });
            setError(new Error("Could not read one of the files."));
        }
    }

    async function pickExtras(event) {
        try {
            setExtras(await load(event.target.files));
        } catch {
            setExtras([]);
            setError(new Error("Could not read one of the files."));
        }
    }

    async function submit() {
        setBusy(true);
        setError(null);
        const values = {};
        for (const spec of declared) {
            const p = picked[spec.id];
            if (spec.type === "text" && p?.text) values[spec.id] = { files: [], text: p.text };
            else if (spec.type !== "text" && p?.files.length) values[spec.id] = { files: p.files, text: null };
        }
        const body = { max_concurrency: n, inputs: extras, values };
        if (reuseFrom) body.reuse_from = reuseFrom;
        try {
            await onSubmit(body);
            onClose();
        } catch (e) {
            setError(e); // the dialog stays open, so the user can fix and retry
            setBusy(false);
        }
    }

    return (
        <div
            className="overlay"
            onClick={(e) => e.target === e.currentTarget && !busy && onClose()}
            onKeyDown={(e) => e.key === "Escape" && !busy && onClose()}
        >
            <div className="dialog" role="dialog" aria-modal="true" aria-label={title}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
                    <h2 style={{ margin: 0 }}>{title}</h2>
                    <button type="button" className="btn-ghost btn-sm" aria-label="Close dialog" disabled={busy} onClick={onClose}>
                        <X size={16} aria-hidden="true" />
                    </button>
                </div>

                {declared.map((spec) => {
                    const old = previous?.values?.[spec.id];
                    return (
                        <fieldset className="input-field" key={spec.id}>
                            <legend>
                                {spec.id}{" "}
                                <span className={`badge ${spec.required ? "badge-violet" : ""}`} style={{ marginLeft: 4 }}>
                                    {spec.required ? "required" : "optional"}
                                </span>
                            </legend>
                            {spec.description && <p className="muted text-xs" style={{ margin: "0 0 8px" }}>{spec.description}</p>}
                            {spec.type === "text" ? (
                                <input
                                    type="text"
                                    style={{ width: "100%" }}
                                    aria-label={`Input ${spec.id}`}
                                    placeholder={spec.default ?? old?.text ?? ""}
                                    value={picked[spec.id]?.text ?? ""}
                                    onChange={(e) => setValue(spec.id, { files: [], text: e.target.value })}
                                />
                            ) : (
                                <input
                                    type="file"
                                    style={{ width: "100%" }}
                                    aria-label={`Input ${spec.id}`}
                                    multiple={spec.type === "files"}
                                    accept={spec.accept.join(",")}
                                    onChange={(e) => pickFiles(spec, e)}
                                />
                            )}
                            <p className="muted text-xs" style={{ margin: "6px 0 0" }}>
                                {spec.type === "file" && `Saved as ${spec.filename}. `}
                                {spec.accept.length > 0 && `Accepted: ${spec.accept.join(", ")}. `}
                            </p>
                            {touched(spec) && problems[spec.id] && (
                                <p className="error" role="alert" style={{ marginTop: 8, marginBottom: 0 }}>{problems[spec.id]}</p>
                            )}
                        </fieldset>
                    );
                })}

                <details open={declared.length === 0}>
                    <summary>Additional files (advanced)</summary>
                    <label className="field" style={{ marginTop: 10, marginBottom: 4 }}>
                        Additional files (optional, text only)
                        <input type="file" multiple onChange={pickExtras} />
                    </label>
                    {previous?.extras?.length > 0 && extras.length === 0 && (
                        <p className="muted text-xs" style={{ margin: "6px 0 0" }}>
                            Keeping from the previous run: {previous.extras.map((f) => f.name).join(", ")}.
                        </p>
                    )}
                    {extrasProblem && <p className="error" role="alert" style={{ marginTop: 8, marginBottom: 0 }}>{extrasProblem}</p>}
                </details>

                <label className="field">
                    Max concurrency (1 to 8)
                    <input
                        type="number"
                        min="1"
                        max="8"
                        value={concurrency}
                        onChange={(e) => setConcurrency(e.target.value)}
                    />
                </label>

                {stillNeeded.length > 0 && (
                    <p className="muted text-xs" style={{ marginBottom: 12 }}>
                        Still needed: {stillNeeded.map((s) => `${s.id} (${problems[s.id].toLowerCase()})`).join(", ")}
                    </p>
                )}
                {error && (
                    <div className="error" role="alert">
                        {error.errors?.length > 0 ? (
                            <ul style={{ margin: 0, paddingLeft: 18 }}>{error.errors.map((m) => <li key={m}>{m}</li>)}</ul>
                        ) : (
                            <span>{error.message}</span>
                        )}
                    </div>
                )}

                <div className="actions" style={{ justifyContent: "flex-end", marginTop: 16 }}>
                    <button type="button" className="btn-secondary" disabled={busy} onClick={onClose}>Close</button>
                    <button type="button" className="btn" disabled={busy || !concurrencyOk || blocked} onClick={submit}>
                        <Play size={14} aria-hidden="true" />
                        Start run
                    </button>
                </div>
            </div>
        </div>
    );
}
