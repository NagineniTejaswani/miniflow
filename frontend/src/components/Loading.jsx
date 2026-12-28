import { Loader2 } from "lucide-react";

export default function Loading({ label = "Loading…" }) {
    return (
        <div className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 8, padding: "12px 0" }}>
            <Loader2 size={16} className="spin" aria-hidden="true" />
            <span>{label}</span>
        </div>
    );
}
