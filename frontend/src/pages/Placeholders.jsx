import { Link } from "react-router-dom";
import { Compass } from "lucide-react";

export function NotFound() {
    return (
        <div className="empty" style={{ maxWidth: 480, margin: "48px auto" }}>
            <div className="empty-icon">
                <Compass size={32} aria-hidden="true" />
            </div>
            <h1 style={{ marginBottom: 8 }}>Page not found</h1>
            <p className="muted" style={{ marginBottom: 18 }}>
                The page you requested does not exist or has moved.
            </p>
            <Link className="btn" to="/">Go to the dashboard</Link>
        </div>
    );
}
