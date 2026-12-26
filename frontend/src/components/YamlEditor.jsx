import { useRef } from "react";

export default function YamlEditor({ value, onChange, disabled = false }) {
    const gutter = useRef(null);
    const count = value.split("\n").length;
    const numbers = Array.from({ length: count }, (_, i) => i + 1).join("\n");

    return (
        <div className="yaml-box">
            <div className="yaml-gutter" ref={gutter} aria-hidden="true">{numbers}</div>
            <textarea
                className="yaml-text"
                aria-label="Workflow YAML"
                value={value}
                wrap="off" /* one text line = one number */
                spellCheck={false}
                disabled={disabled}
                onChange={(e) => onChange(e.target.value)}
                onScroll={(e) => {
                    if (gutter.current) gutter.current.scrollTop = e.target.scrollTop;
                }}
            />
        </div>
    );
}