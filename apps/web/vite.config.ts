import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  // Lets a phone reach `npm run preview` through a Cloudflare quick tunnel (HTTPS) for the phone test.
  preview: { allowedHosts: ['.trycloudflare.com'] },
  test: { include: ['src/**/*.test.ts'] },
})
