import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const proxy = {
  "/api/v1": { target: "http://127.0.0.1:8000", ws: true },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy },
  preview: { port: 5173, strictPort: true, proxy },
});
