import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

const api = process.env.API_URL ?? 'http://localhost:8301'

export default defineConfig({
  plugins: [react()],
  server: { port: 5301, proxy: { '/api': api } },
  test: { environment: 'jsdom', globals: true, setupFiles: ['./src/setup.ts'], include: ['src/**/*.test.{ts,tsx}'] },
})
