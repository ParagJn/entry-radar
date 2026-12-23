import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5310,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8110', changeOrigin: true } },
  },
  preview: { port: 5310, strictPort: true },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
