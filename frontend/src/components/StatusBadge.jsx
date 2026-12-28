import { CheckCircle2, Clock, RotateCw, Slash, XCircle } from "lucide-react";

const ICONS = {
    SUCCESS: CheckCircle2,
    FAILED: XCircle,
    RETRYING: RotateCw,
    CANCELLED: Slash,
    SKIPPED: Slash,
    PENDING: Clock,
    READY: Clock,
};

export default function StatusBadge({ status }) {
    const key = String(status).toUpperCase();
    const Icon = ICONS[key];
    return (
        <span className={`badge badge-${key.toLowerCase()}`}>
            {key === "RUNNING" ? (
                <span className="pulse-dot" aria-hidden="true" />
            ) : Icon ? (
                <Icon size={12} aria-hidden="true" />
            ) : null}
            {status}
        </span>
    );
}
