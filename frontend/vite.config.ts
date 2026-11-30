/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The frontend only ever talks to our own backend under /api (proxied in dev).
// It holds no API keys and never calls an LLM provider directly.
const BACKEND = process.env.BACKEND_URL ?? 'http://127.0.0.1:8010'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5180,
    strictPort: true,
    proxy: { '/api': { target: BACKEND, changeOrigin: false } },
  },
  build: { sourcemap: false },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
