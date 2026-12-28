export default function InputsPreview({ inputs }) {
    if (!inputs || inputs.length === 0) {
        return <p className="muted">No inputs declared. Running it asks for nothing.</p>;
    }
    return (
        <ul className="inputs-list" aria-label="Declared inputs">
            {inputs.map((i) => (
                <li key={i.id}>
                    <strong>{i.id}</strong> <span className="badge">{i.type}</span>{" "}
                    <span className="muted">{i.required ? "required" : "optional"}</span>
                    <div className="job-meta">
                        {i.filename ? `saved as ${i.filename}` : "saved under their own names"}
                        {i.accept.length > 0 && ` · accepts ${i.accept.join(", ")}`}
                        {i.default && ` · default "${i.default}"`}
                    </div>
                    {i.description && <div className="job-meta">{i.description}</div>}
                </li>
            ))}
        </ul>
    );
}