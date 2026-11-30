import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Live mode (npm run dev / build): talks to the local API.
// Demo mode (npm run build:demo): reads web/public/demo, read-only, relative base so it works under any
// GitHub Pages sub-path (routing uses the URL hash in demo mode).
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  base: mode === "demo" ? "./" : "/",
  build: { outDir: mode === "demo" ? "dist-demo" : "dist", sourcemap: false },
  server: { host: "localhost", port: 5173, strictPort: true },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.mjs"],
    css: false,
  },
}));
