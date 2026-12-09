import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  timeout: 90000,
  use: {
    baseURL: process.env.DATAFORGE_E2E_URL || 'http://127.0.0.1:5173',
    channel: process.env.DATAFORGE_E2E_BROWSER || undefined,
    trace: 'retain-on-failure',
  },
})
