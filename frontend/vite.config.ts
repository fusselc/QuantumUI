import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '127.0.0.1',
  },
  test: {
    // Browser tests in e2e/ run with Playwright instead.
    include: ['src/**/*.test.{ts,tsx}'],
    environment: 'jsdom',
    // Vitest blanks out CSS by default; styles.test.ts reads the real stylesheets.
    css: true,
    setupFiles: ['./src/test/setup.ts'],
  },
});
