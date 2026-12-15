import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, proxy API calls to the local FastAPI container; in prod the ingress serves both on one origin.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": "http://127.0.0.1:8080" } },
  test: { environment: "node" },
});
