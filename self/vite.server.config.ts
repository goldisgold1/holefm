import { defineConfig } from 'vite'

// Bundles the Node server (src/server) and the main-process services it reuses
// into out/server/index.js. Dependencies stay external and load from
// node_modules at runtime; Electron is never imported on this path.
export default defineConfig({
  build: {
    ssr: 'src/server/index.ts',
    outDir: 'out/server',
    emptyOutDir: true,
    target: 'node22',
    sourcemap: true,
    minify: false,
    rollupOptions: {
      external: ['electron'],
      output: { format: 'es', entryFileNames: 'index.js' }
    }
  }
})
