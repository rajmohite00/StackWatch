import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    include: [
      "tests/lib/**/*.test.ts",
      "tests/components/status-badge.test.tsx",
      "tests/components/incident-badges.test.tsx",
      "tests/components/verdict-badge.test.tsx",
      "tests/components/safe-markdown.test.tsx",
      "tests/components/phase7-components.test.tsx",
      "tests/components/diff-viewer.test.tsx",
      "tests/components/pr-status-card.test.tsx",
      "tests/components/two-factor-card.test.tsx",
      "tests/components/theme-toggle.test.tsx",
      "tests/components/overview-empty-state.test.tsx",
      "tests/components/bulk-monitor-dialog.test.tsx",
      "tests/components/topbar.test.tsx",
    ],
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "."),
    },
  },
});
