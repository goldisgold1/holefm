import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { viteSingleFile } from 'vite-plugin-singlefile';
import path from 'path';

function renameToCockpitHtml(): Plugin {
  return {
    name: 'rename-to-cockpit-html',
    enforce: 'post',
    generateBundle(_options, bundle) {
      const htmlAsset = bundle['index.html'];
      if (htmlAsset) {
        htmlAsset.fileName = 'cockpit.html';
        delete bundle['index.html'];
        bundle['cockpit.html'] = htmlAsset;
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), viteSingleFile(), renameToCockpitHtml()],
  build: {
    outDir: path.resolve(__dirname, '../dist'),
    emptyOutDir: true,
    cssCodeSplit: false,
    assetsInlineLimit: 100000000,
    rollupOptions: {
      input: path.resolve(__dirname, 'index.html'),
    },
  },
});
