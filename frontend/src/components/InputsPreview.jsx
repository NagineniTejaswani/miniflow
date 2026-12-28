export default function InputsPreview({ inputs }) {
    if (!inputs || inputs.length === 0) {
        return <p className="muted text-xs">No inputs declared. Running it asks for nothing.</p>;
    }
    return (
        <ul className="inputs-list" aria-label="Declared inputs">
            {inputs.map((i) => (
                <li key={i.id}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <strong>{i.id}</strong>
                        <span className="badge">{i.type}</span>
                        <span className={`badge ${i.required ? "badge-violet" : ""}`}>
                            {i.required ? "required" : "optional"}
                        </span>
                    </div>
                    <div className="job-meta" style={{ marginTop: 4 }}>
                        {i.filename ? `saved as ${i.filename}` : "saved under their own names"}
                        {i.accept.length > 0 && ` · accepts ${i.accept.join(", ")}`}
                        {i.default && ` · default "${i.default}"`}
                    </div>
                    {i.description && <div className="job-meta" style={{ marginTop: 2 }}>{i.description}</div>}
                </li>
            ))}
        </ul>
    );
}
