import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  // MapLibre 6 loads its worker from a sibling module via import.meta.url; pre-bundling breaks that.
  optimizeDeps: { exclude: ['maplibre-gl'] },
  test: { include: ['src/**/*.test.ts'] },
})
