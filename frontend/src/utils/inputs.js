export const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
export const MAX_FILES = 10;
export const MAX_CHARS = 5_000_000;

export function readText(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(reader.error);
        reader.readAsText(file);
    });
}

/** files: [{ name, content }]. Returns a message, or null if everything is fine. */
export function checkFiles(files) {
    if (files.length > MAX_FILES) return `At most ${MAX_FILES} files.`;
    const seen = new Set();
    let total = 0;
    for (const f of files) {
        if (!SAFE_NAME.test(f.name)) {
            return `"${f.name}": use letters, digits, '.', '_' and '-' only (no spaces or slashes).`;
        }
        if (seen.has(f.name)) return `Two files are named "${f.name}".`;
        seen.add(f.name);
        if (f.content.includes("\u0000")) {
            return `"${f.name}" looks like a binary file. Only text files are supported.`;
        }
        total += f.content.length;
    }
    if (total > MAX_CHARS) return "The files are larger than 5 MB in total.";
    return null;
}