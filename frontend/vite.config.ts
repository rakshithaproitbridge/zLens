import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the dashboard runs on Vite (port 5173) and forwards API calls to the
// local FastAPI server, so the browser sees ONE origin — exactly like production, where
// FastAPI serves the built files. That keeps the login cookie same-origin (no CORS).
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      "/api": backend,
      "/zlens.js": backend,
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
});
