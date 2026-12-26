import { checkFiles } from "../utils/inputs.js";

const f = (name, content = "x") => ({ name, content });

test("accepts normal files", () => {
    expect(checkFiles([f("orders.csv"), f("config.json")])).toBeNull();
});

test.each(["../evil", "a b.csv", ".hidden", "a/b", ""])("rejects unsafe name %j", (name) => {
    expect(checkFiles([f(name)])).toMatch(/use letters/);
});

test("rejects duplicates, binary content, too many files and too much text", () => {
    expect(checkFiles([f("a.csv"), f("a.csv")])).toMatch(/Two files/);
    expect(checkFiles([f("a.bin", "ab\u0000cd")])).toMatch(/binary/);
    expect(checkFiles(Array.from({ length: 11 }, (_, i) => f(`f${i}.csv`)))).toMatch(/At most/);
    expect(checkFiles([f("big.csv", "x".repeat(5_000_001))])).toMatch(/5 MB/);
});