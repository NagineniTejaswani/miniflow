import CodeMirror from "@uiw/react-codemirror";
import { yaml } from "@codemirror/lang-yaml";

export default function YamlEditor({ value, onChange, disabled = false }) {
    return (
        <div className="yaml-box">
            <CodeMirror
                value={value}
                height="420px"
                style={{ flex: 1, minWidth: 0 }}
                extensions={[yaml()]}
                editable={!disabled}
                onChange={onChange}
            />
        </div>
    );
}