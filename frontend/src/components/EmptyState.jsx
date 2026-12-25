export default function EmptyState({ title, children }) {
    return (
        <div className="empty">
            <h3>{title}</h3>
            {children}
        </div>
    );
}