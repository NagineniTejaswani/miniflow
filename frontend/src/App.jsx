import { Route, Routes } from "react-router-dom";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import Layout from "./components/Layout.jsx";
import { SettingsProvider } from "./hooks/useSettings.js";
import Dashboard from "./pages/Dashboard.jsx";
import EngineStatus from "./pages/EngineStatus.jsx";
import { NotFound } from "./pages/Placeholders.jsx";
import RunDetails from "./pages/RunDetails.jsx";
import Runs from "./pages/Runs.jsx";
import Settings from "./pages/Settings.jsx";
import WorkflowEditor from "./pages/WorkflowEditor.jsx";
import WorkflowPage from "./pages/WorkflowPage.jsx";
import Workflows from "./pages/Workflows.jsx";

export default function App() {
    return (
        <SettingsProvider>
            <ErrorBoundary>
                <Routes>
                    <Route element={<Layout />}>
                        <Route index element={<Dashboard />} />
                        <Route path="workflows" element={<Workflows />} />
                        <Route path="workflows/new" element={<WorkflowEditor />} />
                        <Route path="workflows/:workflowId" element={<WorkflowPage />} />
                        <Route path="workflows/:workflowId/edit" element={<WorkflowEditor />} />
                        <Route path="runs" element={<Runs />} />
                        <Route path="runs/:runId" element={<RunDetails />} />
                        <Route path="system/engine" element={<EngineStatus />} />
                        <Route path="system/settings" element={<Settings />} />
                        <Route path="*" element={<NotFound />} />
                    </Route>
                </Routes>
            </ErrorBoundary>
        </SettingsProvider>
    );
}
