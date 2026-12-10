/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const apiTarget = process.env.VITE_DEV_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 5173,
    watch: process.env.VITE_USE_POLLING === "1" ? { usePolling: true, interval: 300 } : undefined,
    // In development the SPA calls the API on the same origin; Vite forwards these paths.
    proxy: {
      "/api": apiTarget,
      "/healthz": apiTarget,
      "/readyz": apiTarget,
    },
  },
  build: {
    // Maps are written (for an error tracker to upload) but not referenced from the bundles;
    // the production image deletes them, so the original source is never served publicly.
    sourcemap: "hidden",
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    testTimeout: 15_000,
    exclude: ["e2e/**", "node_modules/**"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/test/**", "src/entry-*.tsx", "src/main.tsx"],
      reporter: ["text-summary", "text"],
      // Floors measured in Phase 12 (statements 75.1, branches 64.7, functions 65.3,
      // lines 76.5). CI fails below them; raise them as tests are added, never lower.
      thresholds: { statements: 74, branches: 63, functions: 64, lines: 75 },
    },
  },
});
