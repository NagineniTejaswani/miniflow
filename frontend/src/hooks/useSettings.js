import { createContext, createElement, useCallback, useContext, useState } from "react";
import { DEFAULT_SETTINGS, loadSettings, resetSettings, saveSettings } from "../utils/settings.js";

const SettingsContext = createContext({
    settings: DEFAULT_SETTINGS,
    updateSettings: () => {},
    resetAllSettings: () => {},
});

export function SettingsProvider({ children }) {
    const [settings, setSettings] = useState(() => loadSettings());

    const updateSettings = useCallback((patch) => {
        setSettings((prev) => saveSettings({ ...prev, ...patch }));
    }, []);

    const resetAllSettings = useCallback(() => {
        setSettings(resetSettings());
    }, []);

    return createElement(
        SettingsContext.Provider,
        { value: { settings, updateSettings, resetAllSettings } },
        children,
    );
}

export function useSettings() {
    return useContext(SettingsContext);
}
