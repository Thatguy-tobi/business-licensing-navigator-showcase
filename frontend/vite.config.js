import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite serves the React app in development (npm run dev) and bundles it for the server to serve
// (npm run build, into dist/). In development, /api and /ping go to the demo server on port 8000,
// so the page and the server look like one site and the browser needs no CORS.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    fs: { allow: [".."] },   // the Architecture page reads docs/decisions/at-a-glance.md from the repository
    proxy: { "/api": "http://127.0.0.1:8000", "/ping": "http://127.0.0.1:8000" },
  },
});
