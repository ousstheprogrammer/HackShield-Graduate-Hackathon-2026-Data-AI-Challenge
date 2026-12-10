import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server proxies the API so no CORS or URL configuration is needed locally.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000", "/health": "http://127.0.0.1:8000" } },
});
