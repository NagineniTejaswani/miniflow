const STORAGE_KEY = "miniflow.ui.settings.v1";

export const DEFAULT_SETTINGS = {
    pollingIntervalMs: 3000, // 0 = paused
    tableDensity: "comfortable", // "comfortable" | "compact"
    logLiveFollow: true,
    logShowTimestamps: true,
    logLineWrap: true,
    sidebarCollapsed: false,
};

export function loadSettings() {
    try {
        const raw = window.localStorage.getItem(STORAGE_KEY);
        if (!raw) return { ...DEFAULT_SETTINGS };
        const parsed = JSON.parse(raw);
        return { ...DEFAULT_SETTINGS, ...(parsed && typeof parsed === "object" ? parsed : {}) };
    } catch {
        return { ...DEFAULT_SETTINGS };
    }
}

export function saveSettings(next) {
    const merged = { ...DEFAULT_SETTINGS, ...next };
    try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
    } catch {
        /* ignore storage quota or private mode errors */
    }
    return merged;
}

export function resetSettings() {
    try {
        window.localStorage.removeItem(STORAGE_KEY);
    } catch {
        /* ignore */
    }
    return { ...DEFAULT_SETTINGS };
}
