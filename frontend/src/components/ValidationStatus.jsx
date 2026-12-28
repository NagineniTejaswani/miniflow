import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import ErrorBox from "./ErrorBox.jsx";

export default function ValidationStatus({ check }) {
    if (check.status === "idle") {
        return <p className="muted text-xs" style={{ marginTop: 10 }}>Type or paste YAML, or pick a template.</p>;
    }
    if (check.status === "checking") {
        return (
            <p className="muted text-xs" style={{ marginTop: 10, display: "flex", alignItems: "center", gap: 6 }}>
                <Loader2 size={13} className="spin" aria-hidden="true" /> Checking…
            </p>
        );
    }
    if (check.status === "error") return <ErrorBox error={check.error} />;
    if (check.status === "valid") {
        const n = check.result.jobs.length;
        return (
            <p className="ok">
                <CheckCircle2 size={15} aria-hidden="true" />
                Valid: {check.result.name}, {n} job{n === 1 ? "" : "s"}
            </p>
        );
    }
    return (
        <div className="problems" role="alert">
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <XCircle size={15} aria-hidden="true" />
                <strong>Not valid</strong>
            </div>
            <ul>
                {check.result.errors.map((message) => (
                    <li key={message}>{message}</li>
                ))}
            </ul>
        </div>
    );
}
