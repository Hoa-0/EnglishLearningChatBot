import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Khi phát triển: `npm run dev` (cổng 5173) chuyển /api sang FastAPI ở cổng 8000.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
