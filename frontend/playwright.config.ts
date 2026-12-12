// Browser tests (Phase 6 Step 4): Playwright drives a real Chromium through the website.
// It starts its own API and website on spare ports, so your dev servers can keep running:
//   API     http://127.0.0.1:8100  scripted model (free, same answers every time), its own
//                                  fresh database airline_e2e, rate limits off
//   website http://localhost:5174  talking to that API
// Run:  cd frontend && npx playwright test        (report: npx playwright show-report)
import { defineConfig, devices } from '@playwright/test'

const isWindows = process.platform === 'win32'
// The project's Python: locally the .venv, in GitHub Actions the runner's python.
const python = process.env.PYTHON
  ?? (isWindows ? '..\\.venv\\Scripts\\python.exe' : '../.venv/bin/python')

export default defineConfig({
  testDir: './e2e',
  // One shared test database: run the tests one at a time, in file order.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,  // a flaky test is a bug to fix, not to retry
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
  use: {
    baseURL: 'http://localhost:5174',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  // channel 'chromium': the full browser in its new headless mode (no separate headless shell)
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], channel: 'chromium' } }],
  webServer: [
    {
      // fresh copy of the data first, then the API
      command: `${python} ../scripts/e2e_db.py && ${python} -m uvicorn skydesk.api:app --port 8100`,
      url: 'http://127.0.0.1:8100/demo-customers',  // no database call: safe to poll
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        SKYDESK_SCRIPTED_MODEL: 'on',
        SKYDESK_RATE_LIMITS: 'off',
        APP_DATABASE: 'airline_e2e',
        AGENT_MODEL: 'scripted',
        LANGFUSE_TRACING_ENABLED: 'false',
        ALLOWED_ORIGINS: 'http://localhost:5174',
        PYTHONPATH: '../src',
      },
    },
    {
      command: 'npm run dev -- --port 5174 --strictPort',
      url: 'http://localhost:5174',
      reuseExistingServer: false,
      timeout: 60_000,
      env: { VITE_API_URL: 'http://127.0.0.1:8100' },
    },
  ],
})
