/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { tanstackRouter } from '@tanstack/router-plugin/vite'

// Override when :8000 is taken, e.g. API_URL=http://127.0.0.1:8001 bun run dev
const backend = process.env.API_URL ?? 'http://127.0.0.1:8000'

export default defineConfig({
  // The router plugin must run before react() so it can generate src/routeTree.gen.ts.
  plugins: [tanstackRouter({ target: 'react', autoCodeSplitting: true }), react(), tailwindcss()],
  // Same origin as Django (D1): the session cookie and CSRF work without CORS.
  server: { proxy: { '/api': backend, '/admin': backend } },
  test: { environment: 'jsdom', globals: true },
})
