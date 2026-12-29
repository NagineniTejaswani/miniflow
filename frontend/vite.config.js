import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: globalThis.process?.env?.VITE_BASE_PATH || "/",
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true, // fail instead of silently using another port (CORS allows 5173 only)
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: { environment: "jsdom", setupFiles: "./src/test/setup.js", globals: true },
});