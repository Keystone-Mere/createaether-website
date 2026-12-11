// @ts-check
import { defineConfig } from "astro/config";
import sentry from "@sentry/astro";

// Public releases are privacy-first. Enable diagnostic monitoring only in an
// explicitly approved environment after its data-handling review.
const diagnosticsEnabled = process.env.AETHER_ENABLE_DIAGNOSTICS === "true";

export default defineConfig({
  vite: { build: { sourcemap: false } },
  integrations: diagnosticsEnabled ? [
    sentry({
      project: "createaether-website",
      org: "keystone-mere",
      authToken: process.env.SENTRY_AUTH_TOKEN,
      telemetry: false,
      sourcemaps: { disable: true },
    }),
  ] : [],
});
