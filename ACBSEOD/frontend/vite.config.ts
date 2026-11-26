import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// The ACBS Sentinel API. Set ACBS_API to preview against a backend on another port.
const api = process.env.ACBS_API ?? 'http://localhost:8020'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5190,
    proxy: {
      '/api': api,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
    css: true,
  },
})
