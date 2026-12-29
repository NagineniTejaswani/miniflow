import { useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import {
    Activity,
    ChevronLeft,
    ChevronRight,
    Cpu,
    GitBranch,
    LayoutDashboard,
    Menu,
    PlayCircle,
    Plus,
    Settings as SettingsIcon,
    X,
} from "lucide-react";
import { api } from "../api/client.js";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";

const linkClass = ({ isActive }) => (isActive ? "nav-link active" : "nav-link");

export default function Layout() {
    const { settings, updateSettings } = useSettings();
    const collapsed = settings.sidebarCollapsed;
    const [mobileOpen, setMobileOpen] = useState(false);

    const limits = useApi(
        () => (typeof api.limits === "function" ? api.limits() : Promise.resolve(null)),
        [],
        { refreshMs: settings.pollingIntervalMs > 0 ? Math.max(settings.pollingIntervalMs, 5000) : 0 },
    );

    const activeRuns = limits.data?.active_runs ?? 0;
    const maxRuns = limits.data?.max_active_runs ?? 0;
    const pct = maxRuns > 0 ? Math.min(100, Math.round((activeRuns / maxRuns) * 100)) : 0;

    const closeMobile = () => setMobileOpen(false);

    return (
        <div className={`app-shell ${settings.tableDensity === "compact" ? "density-compact" : ""}`}>
            <div
                className={`sidebar-backdrop ${mobileOpen ? "open" : ""}`}
                onClick={closeMobile}
                aria-hidden="true"
            />

            <aside
                className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}
                aria-label="Primary navigation"
            >
                <div className="sidebar-header">
                    <Link to="/" className="brand" onClick={closeMobile}>
                        <span className="brand-mark" aria-hidden="true">
                            <Activity size={17} />
                        </span>
                        {!collapsed && <span>MiniFlow</span>}
                    </Link>

                    <button
                        type="button"
                        className="sidebar-toggle"
                        aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                        onClick={() => updateSettings({ sidebarCollapsed: !collapsed })}
                        title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                    >
                        {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
                    </button>
                </div>

                <div className="sidebar-cta-wrap">
                    <Link
                        to="/workflows/new"
                        className="sidebar-cta"
                        onClick={closeMobile}
                        title="New workflow"
                    >
                        <Plus size={16} aria-hidden="true" />
                        {!collapsed && <span>New workflow</span>}
                    </Link>
                </div>

                <nav className="sidebar-nav">
                    <div>
                        <div className="nav-section-label">Workspace</div>
                        <div className="nav-list">
                            <NavLink to="/" end className={linkClass} onClick={closeMobile} title="Dashboard">
                                <LayoutDashboard size={17} aria-hidden="true" />
                                {!collapsed && <span>Dashboard</span>}
                            </NavLink>
                            <NavLink to="/workflows" className={linkClass} onClick={closeMobile} title="Workflows">
                                <GitBranch size={17} aria-hidden="true" />
                                {!collapsed && <span>Workflows</span>}
                            </NavLink>
                            <NavLink to="/runs" className={linkClass} onClick={closeMobile} title="Runs">
                                <PlayCircle size={17} aria-hidden="true" />
                                {!collapsed && <span>Runs</span>}
                            </NavLink>
                        </div>
                    </div>

                    <div>
                        <div className="nav-section-label">System</div>
                        <div className="nav-list">
                            <NavLink to="/system/engine" className={linkClass} onClick={closeMobile} title="Engine Status">
                                <Cpu size={17} aria-hidden="true" />
                                {!collapsed && <span>Engine Status</span>}
                            </NavLink>
                            <NavLink to="/system/settings" className={linkClass} onClick={closeMobile} title="Settings">
                                <SettingsIcon size={17} aria-hidden="true" />
                                {!collapsed && <span>Settings</span>}
                            </NavLink>
                        </div>
                    </div>
                </nav>

                {limits.data && !collapsed && (
                    <div className="sidebar-footer">
                        <div className="slots-pill">
                            <span>Run slots</span>
                            <span className="mono">{activeRuns}/{maxRuns}</span>
                        </div>
                        <div className="slots-bar" aria-hidden="true">
                            <div className="slots-bar-fill" style={{ width: `${pct}%` }} />
                        </div>
                    </div>
                )}
            </aside>

            <div className="main-area">
                <header className="mobile-topbar">
                    <Link to="/" className="brand">
                        <span className="brand-mark" aria-hidden="true">
                            <Activity size={16} />
                        </span>
                        <span>MiniFlow</span>
                    </Link>
                    <button
                        type="button"
                        className="btn-ghost"
                        aria-label={mobileOpen ? "Close menu" : "Open menu"}
                        onClick={() => setMobileOpen((o) => !o)}
                    >
                        {mobileOpen ? <X size={20} /> : <Menu size={20} />}
                    </button>
                </header>

                {import.meta.env.VITE_DEMO_MODE === "true" && (
                    <div className="demo-banner" role="status">
                        <span>
                            <strong>Simulated Demo Mode</strong> — Interactive GitHub Pages preview using mock data (no live Docker/FastAPI backend).
                        </span>
                        <a
                            href="https://github.com/NagineniTejaswani/miniflow#docker-compose-quick-start-full-ui--engine"
                            target="_blank"
                            rel="noreferrer"
                        >
                            Run locally with Docker Compose
                        </a>
                    </div>
                )}

                <main className="page">
                    <Outlet />
                </main>
            </div>
        </div>
    );
}
