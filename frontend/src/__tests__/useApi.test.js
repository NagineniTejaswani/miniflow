import { renderHook, waitFor } from "@testing-library/react";
import { useApi } from "../hooks/useApi.js";

test("keeps polling while pollWhile is true", async () => {
    const fetcher = vi.fn().mockResolvedValue({ done: false });
    renderHook(() => useApi(fetcher, [], { refreshMs: 20, pollWhile: (d) => !d.done }));
    await waitFor(() => expect(fetcher.mock.calls.length).toBeGreaterThanOrEqual(3));
});

test("stops polling once pollWhile says nothing can change", async () => {
    const fetcher = vi.fn().mockResolvedValue({ done: true });
    renderHook(() => useApi(fetcher, [], { refreshMs: 20, pollWhile: (d) => !d.done }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 150));
    expect(fetcher).toHaveBeenCalledTimes(1);
});

test("reload() starts polling again", async () => {
    const fetcher = vi.fn().mockResolvedValue({ done: true });
    const { result } = renderHook(() => useApi(fetcher, [], { refreshMs: 20, pollWhile: (d) => !d.done }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    result.current.reload();
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
});