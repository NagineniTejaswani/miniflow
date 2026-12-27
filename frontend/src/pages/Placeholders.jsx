import { Link } from "react-router-dom";

export function NotFound() {
    return (
        <div>
            <h1>Page not found</h1>
            <Link to="/">Go to the dashboard</Link>
        </div>
    );
}