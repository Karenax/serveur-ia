import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  publicDir: false,
  // Le relais distribue un seul script local. Les imports de secours du portail
  // résolvent ici le même module déjà inclus dans ce script.
  resolve: { alias: [{ find: /^(.+)\?kiara-retry=1$/, replacement: "$1" }] },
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
