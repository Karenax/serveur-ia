import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  publicDir: false,
  build: {
    lib: {
      entry: "src/gantt-local.tsx",
      name: "KiaraGanttLocal",
      formats: ["iife"],
      fileName: () => "gantt-local.js",
      cssFileName: "gantt-local",
    },
    cssCodeSplit: false,
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
