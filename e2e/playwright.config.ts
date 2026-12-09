import { defineConfig, devices } from '@playwright/test'

// Needs the Django dev server (API_URL, default :8000); Playwright starts Vite on E2E_PORT.
const port = process.env.E2E_PORT ?? '5173'

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: { baseURL: `http://localhost:${port}` },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `bun run dev --port ${port} --strictPort`,
    cwd: '../frontend',
    url: `http://localhost:${port}`,
    reuseExistingServer: !process.env.CI,
  },
})
