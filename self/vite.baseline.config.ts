import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import current from './vite.web.config.ts'

export default defineConfig({
  ...current,
  plugins: [{ name: 'original-task-page', enforce: 'pre', load(id) {
    if (id.replaceAll('\\', '/').endsWith('/src/renderer/src/pages/TasksProjectsPage.tsx'))
      return readFileSync(resolve('../baseline-TasksProjectsPage.tsx'), 'utf8')
  } }, ...current.plugins!],
  build: { ...current.build, outDir: resolve('out/web-baseline') }
})
