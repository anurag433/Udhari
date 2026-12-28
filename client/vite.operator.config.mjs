import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";

export default defineConfig({
  root: fileURLToPath(new URL("./operator/", import.meta.url)),
  base: "./",
  plugins: [react(), tailwind()],
  build: {
    outDir: "../../backend/private-dist",
    emptyOutDir: true,
    sourcemap: false,
  },
});
