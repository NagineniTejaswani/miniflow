import { RotateCcw } from "lucide-react";
import { api } from "../api/client.js";
import { useApi } from "../hooks/useApi.js";
import { useSettings } from "../hooks/useSettings.js";

const POLL_OPTIONS = [
    { value: 2000, label: "Every 2 seconds" },
    { value: 3000, label: "Every 3 seconds (default)" },
    { value: 5000, label: "Every 5 seconds" },
    { value: 10000, label: "Every 10 seconds" },
    { value: 0, label: "Paused (manual refresh only)" },
];

export default function Settings() {
    const { settings, updateSettings, resetAllSettings } = useSettings();
    const limits = useApi(() => api.limits(), []);

    return (
        <div>
            <div className="page-head">
                <div>
                    <h1>Settings</h1>
                    <p className="page-subtitle">
                        Browser-local UI preferences stored in <code className="mono">localStorage</code>.
                    </p>
                </div>
                <button type="button" className="btn-secondary" onClick={resetAllSettings}>
                    <RotateCcw size={14} aria-hidden="true" />
                    Reset to defaults
                </button>
            </div>

            <div style={{ display: "grid", gap: 18, maxWidth: 720 }}>
                <section className="surface-card">
                    <h2>Live Updates & Layout</h2>

                    <label className="field">
                        Auto-refresh polling interval
                        <select
                            aria-label="Polling interval"
                            value={settings.pollingIntervalMs}
                            onChange={(e) => updateSettings({ pollingIntervalMs: Number(e.target.value) })}
                        >
                            {POLL_OPTIONS.map((o) => (
                                <option key={o.value} value={o.value}>{o.label}</option>
                            ))}
                        </select>
                    </label>

                    <label className="field" style={{ marginBottom: 0 }}>
                        Table row density
                        <select
                            aria-label="Table density"
                            value={settings.tableDensity}
                            onChange={(e) => updateSettings({ tableDensity: e.target.value })}
                        >
                            <option value="comfortable">Comfortable</option>
                            <option value="compact">Compact</option>
                        </select>
                    </label>
                </section>

                <section className="surface-card">
                    <h2>Log Viewer Defaults</h2>
                    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                        <label style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer" }}>
                            <input
                                type="checkbox"
                                checked={settings.logLiveFollow}
                                onChange={(e) => updateSettings({ logLiveFollow: e.target.checked })}
                            />
                            <span>Enable live-follow (auto-scroll) by default</span>
                        </label>

                        <label style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer" }}>
                            <input
                                type="checkbox"
                                checked={settings.logShowTimestamps}
                                onChange={(e) => updateSettings({ logShowTimestamps: e.target.checked })}
                            />
                            <span>Show attempt start/finish timestamps header</span>
                        </label>

                        <label style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer" }}>
                            <input
                                type="checkbox"
                                checked={settings.logLineWrap}
                                onChange={(e) => updateSettings({ logLineWrap: e.target.checked })}
                            />
                            <span>Wrap long log lines</span>
                        </label>
                    </div>
                </section>

                <section className="surface-card">
                    <h2>Backend Configuration (Read-only)</h2>
                    <p className="muted text-xs" style={{ marginTop: 0 }}>
                        Engine limits are configured on the server and cannot be modified from the UI.
                    </p>
                    <div className="kv-grid" style={{ gridTemplateColumns: "200px 1fr", gap: "8px 16px" }}>
                        <span className="kv-key">API Proxy Base</span>
                        <span className="kv-val mono">/api</span>

                        <span className="kv-key">Max Active Runs</span>
                        <span className="kv-val mono">{limits.data ? limits.data.max_active_runs : "—"}</span>
                    </div>
                </section>
            </div>
        </div>
    );
}
