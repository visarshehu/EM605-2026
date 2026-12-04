import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// For local development only: `npm run dev` forwards API calls to a gateway on
// localhost:8080. In the containers the gateway serves both the UI and the APIs.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8080", "/r": "http://localhost:8080" } },
});
