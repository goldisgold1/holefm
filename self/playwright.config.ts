import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  // Native Electron windows share OS-level shortcuts and should not compete in parallel.
  workers: 1,
  use: {
    trace: 'retain-on-failure'
  }
})
