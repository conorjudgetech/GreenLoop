import { defineConfig } from '@playwright/test'

const remote = process.env.E2E_URL
const viewport = { width: 390, height: 844 }

export default defineConfig(remote ? {
  projects: [{ name: 'checks', testDir: 'checks' }],
  timeout: 300_000,
  workers: 1,
  reporter: 'list',
  use: { baseURL: remote, viewport },
} : {
  projects: [{ name: 'e2e', testDir: 'e2e' }, { name: 'checks', testDir: 'checks', testIgnore: 'https.spec.ts' }],
  timeout: 60_000,
  use: { baseURL: 'http://localhost:5301', viewport },
  // Source: https://playwright.dev/docs/test-webserver#multiple-web-servers
  webServer: [
    {
      command: 'rm -f e2e.db && .venv/bin/alembic upgrade head && .venv/bin/python -m app.seed && .venv/bin/uvicorn app.main:app --port 8301',
      cwd: '../backend',
      env: { DATABASE_URL: 'sqlite:///e2e.db', DEVICE_KEY: 'e2e-bin', GEOCODER_URL: '', OPERATOR_EMAILS: 'operator@checks.example' },
      url: 'http://localhost:8301/api/health',
    },
    { command: 'npm run dev', url: 'http://localhost:5301' },
  ],
})
