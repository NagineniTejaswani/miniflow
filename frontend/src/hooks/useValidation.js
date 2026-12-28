import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client.js";

const IDLE = { status: "idle", result: null, error: null };

/**
 * Checks `yaml` with the API 0.6 s after the last change.
 * status: "idle" | "checking" | "valid" | "invalid" | "error"
 * validateNow() skips the wait (used by the Validate button).
 */
export function useValidation(yaml, delay = 600) {
    const [state, setState] = useState(IDLE);
    const [tick, setTick] = useState(0);
    const force = useRef(false);
    const empty = !yaml.trim();

    useEffect(() => {
        if (empty) return undefined;
        let stopped = false; // a reply for old text must never overwrite a newer result
        const wait = force.current ? 0 : delay;
        force.current = false;
        const timer = setTimeout(async () => {
            if (!stopped) setState({ status: "checking", result: null, error: null });
            try {
                const result = await api.validate(yaml);
                if (!stopped) {
                    setState({ status: result.valid ? "valid" : "invalid", result, error: null });
                }
            } catch (error) {
                if (!stopped) setState({ status: "error", result: null, error });
            }
        }, wait);
        return () => {
            stopped = true;
            clearTimeout(timer);
        };
    }, [yaml, empty, delay, tick]);

    const validateNow = useCallback(() => {
        force.current = true;
        setTick((t) => t + 1);
    }, []);

    return { ...(empty ? IDLE : state), validateNow };
}
