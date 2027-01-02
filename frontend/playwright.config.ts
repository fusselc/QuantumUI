import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { defineConfig } from '@playwright/test';

// Keeps test experiments out of the real data folder.
const dataDir = join(tmpdir(), `quantumui-e2e-${Date.now()}`);

// Needs Python with the backend dependencies on the PATH, and ports 8000 and 5173 free.
export default defineConfig({
  testDir: 'e2e',
  testMatch: '**/*.e2e.ts',
  forbidOnly: true,
  retries: 0,
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:5173', browserName: 'chromium' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1280, height: 900 } } },
    { name: 'phone', use: { viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: 'python -m uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8000',
      url: 'http://127.0.0.1:8000/health',
      env: { QUANTUMUI_DATA_DIR: dataDir, QUANTUMUI_HARDWARE_ENABLED: 'false' },
    },
    {
      command: 'npx vite --port 5173 --strictPort',
      url: 'http://127.0.0.1:5173',
    },
  ],
});
