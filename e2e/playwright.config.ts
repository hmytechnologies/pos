import { defineConfig, devices } from '@playwright/test'

// Two ways to run:
// - Dev (default): needs the Django dev server (API_URL, default :8000); Playwright starts
//   Vite on E2E_PORT.
// - Production build: E2E_BASE_URL=https://localhost:8443 runs against a deployed stack
//   (deploy/README.md) and starts nothing.
const port = process.env.E2E_PORT ?? '5173'
const deployed = process.env.E2E_BASE_URL
const baseURL = deployed ?? `http://localhost:${port}`

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: {
    baseURL,
    // A local stack serves Caddy's own certificate.
    ignoreHTTPSErrors: !!deployed,
    // Django checks the Origin of HTTPS POSTs. Browsers send it; page.request (used by the
    // tests' API helpers) does not.
    extraHTTPHeaders: deployed ? { Origin: new URL(deployed).origin } : undefined,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: deployed
    ? undefined
    : {
        command: `bun run dev --port ${port} --strictPort`,
        cwd: '../frontend',
        url: `http://localhost:${port}`,
        reuseExistingServer: !process.env.CI,
      },
})
