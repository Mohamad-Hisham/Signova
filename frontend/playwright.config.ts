import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const root = fileURLToPath(new URL("..", import.meta.url));
const frontend = fileURLToPath(new URL(".", import.meta.url));
const virtualEnvironment = fileURLToPath(new URL("../.venv/bin/python", import.meta.url));
const python = process.env.SIGNOVA_E2E_PYTHON ??
  (existsSync(virtualEnvironment) ? virtualEnvironment : "python");
const quotedPython = "'" + python.replaceAll("'", "'\\''") + "'";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.e2e.ts",
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://127.0.0.1:5173",
    browserName: "chromium",
    permissions: ["clipboard-read", "clipboard-write"],
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: quotedPython + " -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 262144 --ws-max-queue 1 --ws-per-message-deflate false",
      cwd: root,
      url: "http://127.0.0.1:8000/api/v1/health/live",
      reuseExistingServer: !process.env.CI,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
      cwd: frontend,
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
    },
  ],
});
