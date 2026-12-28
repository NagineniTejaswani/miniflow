import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Check, FileCode2, Play, Save, Sparkles, X } from "lucide-react";
import { api } from "../api/client.js";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import DependencyPreview from "../components/DependencyPreview.jsx";
import ErrorBox from "../components/ErrorBox.jsx";
import InputsPreview from "../components/InputsPreview.jsx";
import Loading from "../components/Loading.jsx";
import ValidationStatus from "../components/ValidationStatus.jsx";
import WorkflowRunDialog from "../components/WorkflowRunDialog.jsx";
import YamlEditor from "../components/YamlEditor.jsx";
import { useApi } from "../hooks/useApi.js";
import { useValidation } from "../hooks/useValidation.js";
import { TEMPLATES } from "../templates/index.js";

export default function WorkflowEditor() {
    const { workflowId } = useParams();
    const isNew = !workflowId;
    const navigate = useNavigate();

    const loaded = useApi(
        () => (workflowId ? api.getWorkflow(workflowId) : Promise.resolve(null)),
        [workflowId],
    );
    const [yaml, setYaml] = useState(null);
    const [saving, setSaving] = useState(false);
    const [saveError, setSaveError] = useState(null);
    const [showRun, setShowRun] = useState(false);
    const [scratchChosen, setScratchChosen] = useState(false);
    const [selectedTemplate, setSelectedTemplate] = useState("");
    const [pendingAction, setPendingAction] = useState(null); // { type: "template", id } | { type: "close" }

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

    useEffect(() => {
        if (!dirty) return undefined;
        const warn = (e) => {
            e.preventDefault();
            e.returnValue = "";
        };
        window.addEventListener("beforeunload", warn);
        return () => window.removeEventListener("beforeunload", warn);
    }, [dirty]);

    function applyTemplateNow(id) {
        const template = TEMPLATES.find((t) => t.id === id);
        if (!template) return;
        setYaml(template.yaml);
        setSelectedTemplate(id);
        setScratchChosen(true);
        setSaveError(null);
    }

    function applyTemplate(id) {
        if (!id) return;
        if (dirty) {
            setPendingAction({ type: "template", id });
            return;
        }
        applyTemplateNow(id);
    }

    function close() {
        if (dirty) {
            setPendingAction({ type: "close" });
            return;
        }
        navigate(isNew ? "/workflows" : `/workflows/${workflowId}`);
    }

    function confirmPending() {
        if (!pendingAction) return;
        const action = pendingAction;
        setPendingAction(null);
        if (action.type === "template") {
            applyTemplateNow(action.id);
        } else if (action.type === "close") {
            navigate(isNew ? "/workflows" : `/workflows/${workflowId}`);
        }
    }

    async function save() {
        setSaving(true);
        setSaveError(null);
        try {
            const saved = isNew ? await api.createWorkflow(text) : await api.updateWorkflow(workflowId, text);
            navigate(`/workflows/${saved.workflow_id}`);
        } catch (e) {
            setSaveError(e);
            setSaving(false);
        }
    }

    if (!isNew && loaded.loading && !loaded.data) return <Loading />;
    if (!isNew && !loaded.data) return <ErrorBox error={loaded.error} onRetry={loaded.reload} />;

    const canSave = !saving && !locked && dirty && check.status === "valid";
    const showTemplateCards = isNew && !scratchChosen && text === "";

    return (
        <div>
            <div className="breadcrumb">
                <Link to="/workflows">Workflows</Link>
                <span>/</span>
                {isNew ? (
                    <span>New workflow</span>
                ) : (
                    <>
                        <Link to={`/workflows/${workflowId}`}>{loaded.data.name}</Link>
                        <span>/</span>
                        <span>Edit</span>
                    </>
                )}
            </div>

            <div className="page-head">
                <div>
                    <h1>{isNew ? "New workflow" : `Edit ${loaded.data.name}`}</h1>
                    <p className="page-subtitle">
                        Define jobs, Docker images, dependencies, and inputs in YAML.
                    </p>
                </div>
                <div className="actions">
                    {isNew && (
                        <select
                            aria-label="Start from template"
                            value={selectedTemplate}
                            onChange={(e) => applyTemplate(e.target.value)}
                        >
                            <option value="">Start from template…</option>
                            {TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                        </select>
                    )}
                    <button type="button" className="btn-secondary" disabled={!text.trim()} onClick={check.validateNow}>
                        <Check size={14} aria-hidden="true" />
                        Validate
                    </button>
                    <button type="button" className="btn" disabled={!canSave} onClick={save}>
                        <Save size={14} aria-hidden="true" />
                        Save
                    </button>
                    {!isNew && (
                        <button
                            type="button"
                            className="btn-secondary"
                            disabled={dirty}
                            title={dirty ? "Save your changes first" : "Run workflow"}
                            onClick={() => setShowRun(true)}
                        >
                            <Play size={14} aria-hidden="true" />
                            Run
                        </button>
                    )}
                    <button type="button" className="btn-ghost" onClick={close}>
                        <X size={14} aria-hidden="true" />
                        Close
                    </button>
                </div>
            </div>

            {locked && (
                <div className="error">This workflow has a running run, so it cannot be edited now.</div>
            )}
            <ErrorBox error={saveError} />

            {showTemplateCards && (
                <section className="section-block" aria-label="Workflow templates">
                    <div className="section-head">
                        <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
                            <Sparkles size={16} color="#a78bfa" aria-hidden="true" />
                            Choose a template to get started
                        </h2>
                    </div>
                    <div className="template-grid">
                        {TEMPLATES.map((t) => (
                            <button
                                type="button"
                                key={t.id}
                                className="template-card"
                                onClick={() => applyTemplateNow(t.id)}
                            >
                                <span className="template-card-title">{t.label}</span>
                                <span className="template-card-desc">{t.description}</span>
                            </button>
                        ))}
                        <button
                            type="button"
                            className="template-card"
                            onClick={() => setScratchChosen(true)}
                        >
                            <span className="template-card-title" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                                <FileCode2 size={14} aria-hidden="true" />
                                Start from scratch
                            </span>
                            <span className="template-card-desc">
                                Write a blank YAML workflow definition from the ground up.
                            </span>
                        </button>
                    </div>
                </section>
            )}

            <div className="editor-grid">
                <div>
                    <YamlEditor value={text} onChange={setYaml} disabled={locked} />
                    <ValidationStatus check={check} />
                    {dirty && <p className="muted text-xs" style={{ marginTop: 6 }}>Unsaved changes</p>}
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
                    <div>
                        <h2 className="tight">Dependency preview</h2>
                        {check.status === "valid" ? (
                            <DependencyPreview jobs={check.result.jobs} />
                        ) : (
                            <div className="surface-card">
                                <p className="muted" style={{ margin: 0 }}>
                                    The preview appears when the YAML is valid.
                                </p>
                            </div>
                        )}
                    </div>
                    <div>
                        <h2 className="tight">Inputs</h2>
                        {check.status === "valid" ? (
                            <div className="surface-card">
                                <InputsPreview inputs={check.result.inputs} />
                            </div>
                        ) : (
                            <div className="surface-card">
                                <p className="muted text-xs" style={{ margin: 0 }}>
                                    Declared workflow inputs will appear here once YAML is valid.
                                </p>
                            </div>
                        )}
                    </div>
                </div>
            </div>

            {showRun && (
                <WorkflowRunDialog
                    workflow={loaded.data}
                    onClose={() => setShowRun(false)}
                    onStarted={() => navigate(`/workflows/${workflowId}`)}
                />
            )}

            <ConfirmDialog
                open={Boolean(pendingAction)}
                title={pendingAction?.type === "template" ? "Replace YAML with template?" : "Discard unsaved changes?"}
                message={
                    pendingAction?.type === "template"
                        ? "Replace what you typed with this template?"
                        : "Discard unsaved changes?"
                }
                confirmLabel={pendingAction?.type === "template" ? "Replace" : "Discard"}
                danger
                onConfirm={confirmPending}
                onCancel={() => setPendingAction(null)}
            />
        </div>
    );
}
