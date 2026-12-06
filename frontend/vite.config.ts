import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, loadEnv } from "vite";

// The browser only talks to the backend; API keys for Olostep / Cyberwave / LLM never reach this bundle.
export default defineConfig(({ mode }) => {
  const backend = loadEnv(mode, ".", "").BACKEND_URL || "http://localhost:8000";
  return {
    plugins: [react(), tailwindcss()],
    server: { port: 5173, proxy: { "/api": backend } },
    preview: { port: 4173, proxy: { "/api": backend } },
  };
});
