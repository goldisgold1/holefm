import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from "/root/vite7/node_modules/@vitejs/plugin-react/dist/index.js"

// The browser build of the renderer, served by the TranscendenceOS server
// (out/web). `npm run dev:web` serves it with hot reload and proxies the API
// to a server started with `npm run start:server`.
export default defineConfig({
  root: resolve('src/renderer'),
  base: '/',
  resolve: {
    alias: {
      '@renderer': resolve('src/renderer/src'),
      '@shared': resolve('src/shared')
    }
  },
  plugins: [react()],
  build: {
    outDir: resolve("out/web-new"),
    emptyOutDir: true,
    target: 'es2022',
    chunkSizeWarningLimit: 1200
  },
  server: {
    host: '127.0.0.1',
    port: 5174,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8795' },
      '/media': { target: 'http://127.0.0.1:8795' }
    }
  }
})
