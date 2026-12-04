import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { engineBridge } from './scripts/bridge-plugin.mts'

// The renderer is a plain web app: `base: './'` makes the production build
// load from file:// inside Electron.  `engineBridge` adds the /__bridge
// endpoints to the dev server so the UI can also be opened in a browser.
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss(), engineBridge()],
  // `allowedHosts` lets the dev server answer through a proxy hostname.
  server: { host: '0.0.0.0', port: 5173, allowedHosts: true },
  preview: { host: '0.0.0.0', port: 4173, allowedHosts: true },
  build: { outDir: 'dist/renderer', emptyOutDir: true, chunkSizeWarningLimit: 1200 },
})
