import { formatDuration } from "../utils/format.js";

test("formats durations", () => {
    expect(formatDuration(null)).toBe("—");
    expect(formatDuration(5)).toBe("5.0s");
    expect(formatDuration(65)).toBe("1m 5s");
    expect(formatDuration(119.7)).toBe("2m 0s");
    expect(formatDuration(3700)).toBe("1h 1m");
});