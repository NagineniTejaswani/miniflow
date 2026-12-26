import ErrorBox from "./ErrorBox.jsx";

export default function ValidationStatus({ check }) {
    if (check.status === "idle") {
        return <p className="muted">Type or paste YAML, or pick a template.</p>;
    }
    if (check.status === "checking") return <p className="muted">Checking…</p>;
    if (check.status === "error") return <ErrorBox error={check.error} />;
    if (check.status === "valid") {
        const n = check.result.jobs.length;
        return (
            <p className="ok">
                ✓ Valid: {check.result.name}, {n} job{n === 1 ? "" : "s"}
            </p>
        );
    }
    return (
        <div className="problems" role="alert">
            <strong>✗ Not valid</strong>
            <ul>
                {check.result.errors.map((message) => (
                    <li key={message}>{message}</li>
                ))}
            </ul>
        </div>
    );
}