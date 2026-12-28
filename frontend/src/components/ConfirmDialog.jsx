import { AlertTriangle } from "lucide-react";

export default function ConfirmDialog({
    open,
    title,
    message,
    confirmLabel = "Confirm",
    cancelLabel = "Cancel",
    danger = false,
    busy = false,
    onConfirm,
    onCancel,
}) {
    if (!open) return null;
    return (
        <div
            className="overlay"
            onClick={(e) => e.target === e.currentTarget && !busy && onCancel()}
            onKeyDown={(e) => e.key === "Escape" && !busy && onCancel()}
        >
            <div className="dialog" role="dialog" aria-modal="true" aria-label={title}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
                    {danger && <AlertTriangle size={20} color="#f59e0b" aria-hidden="true" />}
                    <h2 style={{ margin: 0 }}>{title}</h2>
                </div>
                <p className="muted" style={{ margin: "0 0 18px" }}>{message}</p>
                <div className="actions" style={{ justifyContent: "flex-end" }}>
                    <button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>
                        {cancelLabel}
                    </button>
                    <button
                        type="button"
                        className={danger ? "btn-danger" : "btn"}
                        disabled={busy}
                        onClick={onConfirm}
                    >
                        {confirmLabel}
                    </button>
                </div>
            </div>
        </div>
    );
}
