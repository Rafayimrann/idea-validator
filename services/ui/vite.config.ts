/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI always calls the API with relative URLs (/api/...). In production the Ingress (or the
// nginx in this image, for docker-compose) routes /api to the gateway, so no API address is
// baked into the bundle. In `npm run dev`, Vite proxies /api to API_PROXY (default the local gateway).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": process.env.API_PROXY ?? "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
