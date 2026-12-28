import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client.js";
import DependencyPreview from "../components/DependencyPreview.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import Loading from "../components/Loading.jsx";
import RunDialog from "../components/RunDialog.jsx";
import ValidationStatus from "../components/ValidationStatus.jsx";
import YamlEditor from "../components/YamlEditor.jsx";
import { useApi } from "../hooks/useApi.js";
import { useValidation } from "../hooks/useValidation.js";
import { TEMPLATES } from "../templates/index.js";
import InputsPreview from "../components/InputsPreview.jsx";

export default function WorkflowEditor() {
    const { workflowId } = useParams(); // undefined on /workflows/new
    const isNew = !workflowId;
    const navigate = useNavigate();

    const loaded = useApi(
        () => (workflowId ? api.getWorkflow(workflowId) : Promise.resolve(null)),
        [workflowId],
    );
    const [yaml, setYaml] = useState(null); // null = not initialised yet
    const [saving, setSaving] = useState(false);
    const [saveError, setSaveError] = useState(null);
    const [showRun, setShowRun] = useState(false);

    useEffect(() => {
        if (yaml !== null) return;
        if (isNew) setYaml("");
        else if (loaded.data) setYaml(loaded.data.yaml);
    }, [yaml, isNew, loaded.data]);

    const text = yaml ?? "";
    const baseline = isNew ? "" : loaded.data?.yaml ?? "";
    const dirty = yaml !== null && text !== baseline;
    const locked = !isNew && Boolean(loaded.data?.has_running_run);
    const check = useValidation(text);

    // Warn when closing or reloading the tab with unsaved changes.
    useEffect(() => {
        if (!dirty) return undefined;
        const warn = (e) => {
            e.preventDefault();
            e.returnValue = "";
        };
        window.addEventListener("beforeunload", warn);
        return () => window.removeEventListener("beforeunload", warn);
    }, [dirty]);

    function applyTemplate(id) {
        const template = TEMPLATES.find((t) => t.id === id);
        if (!template) return;
        if (dirty && !window.confirm("Replace what you typed with this template?")) return;
        setYaml(template.yaml);
        setSaveError(null);
    }

    function close() {
        if (dirty && !window.confirm("Discard unsaved changes?")) return;
        navigate(isNew ? "/workflows" : `/workflows/${workflowId}`);
    }

    async function save() {
        setSaving(true);
        setSaveError(null);
        try {
            const saved = isNew ? await api.createWorkflow(text) : await api.updateWorkflow(workflowId, text);
            navigate(`/workflows/${saved.workflow_id}`);
        } catch (e) {
            setSaveError(e); // 409 name taken or run active, 422 invalid
            setSaving(false);
        }
    }

    if (!isNew && loaded.loading && !loaded.data) return <Loading />;
    if (!isNew && !loaded.data) return <ErrorBox error={loaded.error} onRetry={loaded.reload} />;

    const canSave = !saving && !locked && dirty && check.status === "valid";

    return (
        <div>
            <div className="page-head">
                <h1>{isNew ? "New workflow" : `Edit ${loaded.data.name}`}</h1>
                <div className="actions">
                    {isNew && (
                        <select aria-label="Start from template" value="" onChange={(e) => applyTemplate(e.target.value)}>
                            <option value="">Start from template…</option>
                            {TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                        </select>
                    )}
                    <button disabled={!text.trim()} onClick={check.validateNow}>Validate</button>
                    <button className="btn" disabled={!canSave} onClick={save}>Save</button>
                    {!isNew && (
                        <button disabled={dirty} title={dirty ? "Save your changes first" : ""}
                            onClick={() => setShowRun(true)}>
                            Run
                        </button>
                    )}
                    <button onClick={close}>Close</button>
                </div>
            </div>

            {locked && (
                <div className="error">This workflow has a running run, so it cannot be edited now.</div>
            )}
            <ErrorBox error={saveError} />

            <div className="editor-grid">
                <div>
                    <YamlEditor value={text} onChange={setYaml} disabled={locked} />
                    <ValidationStatus check={check} />
                    {dirty && <p className="muted">Unsaved changes</p>}
                </div>
                <div>
                    <h2 className="tight">Dependency preview</h2>
                    {check.status === "valid" ? (
                        <>
                            <DependencyPreview jobs={check.result.jobs} />
                            <h2>Inputs</h2>
                            <InputsPreview inputs={check.result.inputs} />
                        </>
                    ) : (
                        <p className="muted">The preview appears when the YAML is valid.</p>
                    )}
                </div>
            </div>

            {showRun && (
                <WorkflowRunDialog
                    workflow={loaded.data}
                    onClose={() => setShowRun(false)}
                    onStarted={() => navigate(`/workflows/${workflowId}`)}
                />
            )}
        </div>
    );
}