import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

import { savedReviews } from "./savedReviews.mjs";

export default defineConfig({
  plugins: [react(), savedReviews()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api/ada": "http://127.0.0.1:8000",
    },
  },
});
