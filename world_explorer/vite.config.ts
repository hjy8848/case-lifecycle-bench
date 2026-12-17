import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/world", "/merchants", "/orders", "/customers", "/logistics", "/parcels", "/tickets", "/events", "/cases"].map(
        (path) => [path, api],
      ),
    ),
  },
});
