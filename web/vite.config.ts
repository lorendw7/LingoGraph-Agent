import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run dev` serves the page on :5173 and passes API calls to the service on :8080
// (uvicorn service:app --port 8080, or gcloud run services proxy ... --port 8080).
// `npm run build` writes web/dist, which service.py serves at "/".
const api = "http://localhost:8080";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/words": api, "/health": api } },
});
