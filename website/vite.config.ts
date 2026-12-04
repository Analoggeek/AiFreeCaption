import { defineConfig } from 'vite'

// Relative base: the built site works from any folder or sub-path (GitHub
// Pages, a preview link, a local file server).
export default defineConfig({
  base: './',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    host: '0.0.0.0',
    port: 5174,
    strictPort: true,
    allowedHosts: true,
    // The page imports ../../shared/caption-styles.json.
    fs: { allow: ['..'] },
  },
  preview: {
    host: '0.0.0.0',
    port: 4174,
    allowedHosts: true,
  },
})
