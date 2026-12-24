import { NavLink, Outlet } from "react-router-dom";

const linkClass = ({ isActive }) => (isActive ? "nav-link active" : "nav-link");

export default function Layout() {
    return (
        <div>
            <header className="topbar">
                <span className="brand">MiniFlow</span>
                <nav>
                    <NavLink to="/" end className={linkClass}>Dashboard</NavLink>
                    <NavLink to="/workflows" className={linkClass}>Workflows</NavLink>
                    <NavLink to="/runs" className={linkClass}>Runs</NavLink>
                </nav>
            </header>
            <main className="page">
                <Outlet />
            </main>
        </div>
    );
}