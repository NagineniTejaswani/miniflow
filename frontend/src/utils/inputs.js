export const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
export const MAX_FILES = 10;
export const MAX_CHARS = 5_000_000;
export const MAX_TEXT = 10_000;

export function acceptsName(name, accept) {
    return !accept || accept.length === 0 || accept.some((a) => name.toLowerCase().endsWith(a.toLowerCase()));
}

function fileProblem(spec, files) {
    for (const f of files) {
        if (!acceptsName(f.name, spec.accept)) return `"${f.name}" must be ${spec.accept.join(" or ")}.`;
        if (f.content.includes("\u0000")) return `"${f.name}" looks like a binary file.`;
        if (!f.content.trim()) return `"${f.name}" is empty.`;
        if (spec.type === "files" && !SAFE_NAME.test(f.name)) {
            return `"${f.name}": use letters, digits, '.', '_' and '-' only.`;
        }
    }
    if (spec.type === "files") {
        if (files.length > spec.max_files) return `At most ${spec.max_files} files.`;
        if (new Set(files.map((f) => f.name)).size !== files.length) return "Two files have the same name.";
    }
    return null;
}

/**
 * declared: InputInfo[] from the API; picked: { id: { files, text } }; previous: RunInputs or null.
 * Returns { id: message } for every input that is not OK. The backend re-checks everything.
 */
export function checkDeclared(declared, picked, previous = null) {
    const problems = {};
    for (const spec of declared) {
        const p = picked[spec.id] ?? { files: [], text: "" };
        const hasNew = spec.type === "text" ? Boolean(p.text) : p.files.length > 0;
        if (!hasNew) {
            const old = previous?.values?.[spec.id];
            const hasOld = Boolean(old && (old.files.length > 0 || old.text));
            const hasDefault = spec.type === "text" && Boolean(spec.default);
            if (spec.required && !hasOld && !hasDefault) {
                problems[spec.id] = spec.type === "text" ? "A value is required." : "A file is required.";
            }
            continue;
        }
        if (spec.type === "text") {
            if (p.text.length > MAX_TEXT) problems[spec.id] = `At most ${MAX_TEXT} characters.`;
            continue;
        }
        if (spec.type === "file" && p.files.length !== 1) {
            problems[spec.id] = "Choose exactly one file.";
            continue;
        }
        const message = fileProblem(spec, p.files);
        if (message) problems[spec.id] = message;
    }
    return problems;
}

/** "orders.csv", "extra_data (files, optional)", ... for "Needs:" labels */
export function inputLabel(i) {
    const name = i.type === "file" ? i.filename : `${i.id} (${i.type})`;
    return i.required ? name : `${name}, optional`;
}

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