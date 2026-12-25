import { useCallback, useEffect, useRef, useState } from "react";

/**
 * useApi(() => api.listRuns(...), [deps], { refreshMs: 3000 })
 * Returns { data, error, loading, reload }.
 * - loads when the component appears and whenever `deps` change
 * - repeats every `refreshMs` milliseconds when refreshMs > 0 (polling)
 * - if a refresh fails, the OLD data stays visible alongside the error
 */
export function useApi(fetcher, deps = [], { refreshMs = 0 } = {}) {
    const [state, setState] = useState({ data: null, error: null, loading: true });
    const [tick, setTick] = useState(0);
    const fetcherRef = useRef(fetcher);
    fetcherRef.current = fetcher; // always call the newest version of the function

    useEffect(() => {
        let stopped = false; // ignore replies that arrive after we moved on
        async function load() {
            try {
                const data = await fetcherRef.current();
                if (!stopped) setState({ data, error: null, loading: false });
            } catch (error) {
                if (!stopped) setState((old) => ({ data: old.data, error, loading: false }));
            }
        }
        load();
        const timer = refreshMs > 0 ? setInterval(load, refreshMs) : null;
        return () => {
            stopped = true;
            if (timer) clearInterval(timer);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [...deps, refreshMs, tick]);

    const reload = useCallback(() => setTick((t) => t + 1), []);
    return { ...state, reload };
}