export default function ErrorBox({ error, onRetry }) {
    if (!error) return null;
    return (
        <div className="error" role="alert">
            <span>{error.message}</span>
            {onRetry && <button onClick={onRetry}>Retry</button>}
        </div>
    );
}