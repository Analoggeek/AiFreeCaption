import { defineConfig } from 'vite'

// The site is built from src/ (its index.html is the entry) and written to
// dist/; scripts/publish.mjs then copies it to the repository root, which is
// what GitHub Pages serves. Relative base: the built site works from any
// folder or sub-path (GitHub Pages at /AiFreeCaption/, a preview link, a
// local file server).
export default defineConfig({
  root: 'src',
  publicDir: '../public',
  base: './',
  build: {
    outDir: '../dist',
    emptyOutDir: true,
  },
  server: {
    host: '0.0.0.0',
    port: 5174,
    strictPort: true,
    allowedHosts: true,
    // src/data.ts imports ../shared/caption-styles.json.
    fs: { allow: ['..'] },
  },
  preview: {
    host: '0.0.0.0',
    port: 4174,
    allowedHosts: true,
  },
})
