import { Inbox } from "lucide-react";

export default function EmptyState({ title, icon: Icon = Inbox, children }) {
    return (
        <div className="empty">
            <div className="empty-icon">
                <Icon size={28} aria-hidden="true" />
            </div>
            <h3>{title}</h3>
            {children}
        </div>
    );
}
