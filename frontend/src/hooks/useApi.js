import { useCallback, useEffect, useRef, useState } from "react";

/**
 * useApi(() => api.getRun(id), [id], { refreshMs: 2000, pollWhile: (data) => data.status === "RUNNING" })
 * Returns { data, error, loading, reload }.
 * - loads when the component appears and whenever `deps` change
 * - repeats every `refreshMs` ms; if `pollWhile(data)` returns false, polling stops
 *   (reload() starts it again)
 * - if a refresh fails, the OLD data stays visible alongside the error
 */
export function useApi(fetcher, deps = [], { refreshMs = 0, pollWhile = null } = {}) {
    const [state, setState] = useState({ data: null, error: null, loading: true });
    const [tick, setTick] = useState(0);
    const fetcherRef = useRef(fetcher);
    fetcherRef.current = fetcher;
    const pollRef = useRef(pollWhile);
    pollRef.current = pollWhile;

    useEffect(() => {
        let stopped = false; // ignore replies that arrive after we moved on
        let timer = null;
        async function load() {
            try {
                const data = await fetcherRef.current();
                if (stopped) return;
                setState({ data, error: null, loading: false });
                if (timer && pollRef.current && !pollRef.current(data)) {
                    clearInterval(timer); // nothing can change any more
                    timer = null;
                }
            } catch (error) {
                if (!stopped) setState((old) => ({ data: old.data, error, loading: false }));
            }
        }
        load();
        timer = refreshMs > 0 ? setInterval(load, refreshMs) : null;
        return () => {
            stopped = true;
            if (timer) clearInterval(timer);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [...deps, refreshMs, tick]);

    const reload = useCallback(() => setTick((t) => t + 1), []);
    return { ...state, reload };
}