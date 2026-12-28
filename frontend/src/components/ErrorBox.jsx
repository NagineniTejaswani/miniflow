import { AlertCircle, RefreshCw } from "lucide-react";

export default function ErrorBox({ error, onRetry }) {
    if (!error) return null;
    return (
        <div className="error" role="alert">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <AlertCircle size={16} aria-hidden="true" />
                <span>{error.message}</span>
            </div>
            {onRetry && (
                <button type="button" className="btn-secondary btn-sm" onClick={onRetry}>
                    <RefreshCw size={13} aria-hidden="true" />
                    Retry
                </button>
            )}
        </div>
    );
}
