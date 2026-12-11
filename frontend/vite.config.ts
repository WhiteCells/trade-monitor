import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/** 开发代理端口跟随 config/config.toml 的 [server] port，避免再维护第二份。 */
function apiTarget(): string {
  try {
    const path = fileURLToPath(new URL("../config/config.toml", import.meta.url));
    const section = readFileSync(path, "utf8")
      .split(/^\s*\[/m)
      .find((part) => part.startsWith("server]"));
    const port = section?.match(/^\s*port\s*=\s*(\d+)/m)?.[1];
    return `http://127.0.0.1:${port ?? "8000"}`;
  } catch {
    return "http://127.0.0.1:8000";
  }
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: apiTarget(),
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-router-dom"],
          query: ["@tanstack/react-query"],
          charts: ["lightweight-charts"],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: true,
    restoreMocks: true,
  },
});
