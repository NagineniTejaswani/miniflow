import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import { EditorPlaceholder, NotFound, RunPlaceholder } from "./pages/Placeholders.jsx";
import Runs from "./pages/Runs.jsx";
import Workflows from "./pages/Workflows.jsx"
import WorkflowPage from "./pages/WorkflowPage.jsx";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="workflows" element={<Workflows />} />
        <Route path="workflows/new" element={<EditorPlaceholder />} />
        <Route path="workflows/:workflowId" element={<WorkflowPage />} />
        <Route path="workflows/:workflowId/edit" element={<EditorPlaceholder />} />
        <Route path="runs" element={<Runs />} />
        <Route path="runs/:runId" element={<RunPlaceholder />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}