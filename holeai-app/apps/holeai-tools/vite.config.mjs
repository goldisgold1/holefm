// Hole AI tools, web version (HoleAI Generate → Tools, served at /generate/tools/ behind the sign-in). src/web-node.ts stands
// in for Electron's Node: AI-API tools work through the tools host; file and ffmpeg tools stay in the desktop app.
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from 'tailwindcss';
import autoprefixer from 'autoprefixer';
import { fileURLToPath } from 'url';

const here = fileURLToPath(new URL('.', import.meta.url));
export default defineConfig({
  root: here,
  base: '/generate/tools/',
  plugins: [react()],
  // The chatting theme (docs/GENERATE-THEME.md): the app's palettes remapped to the dashboard's dark tokens, so its class names
  // stay as they are; violet stays the accent (the dashboard's), sky becomes the same accent.
  css: { postcss: { plugins: [tailwind({ content: [`${here}index.html`, `${here}src/**/*.{js,ts,jsx,tsx,mjs}`], theme: { extend: { colors: {
    zinc: { 50: '#f7f7f8', 100: '#e1e4e8', 200: '#c9ced4', 300: '#adb3ba', 400: '#8b949e', 500: '#6e7681', 600: '#4f555b', 700: '#40454a', 800: '#31363b', 900: '#1a1a1a', 950: '#141414' },
    sky: { 50: '#f5f3ff', 100: '#ede9fe', 200: '#ddd6fe', 300: '#c4b5fd', 400: '#a78bfa', 500: '#8b5cf6', 600: '#7c3aed', 700: '#6d28d9', 800: '#5b21b6', 900: '#4c1d95', 950: '#2e1065' },
    emerald: { 300: '#85e89d', 400: '#34d058', 500: '#28a745', 600: '#22863a', 700: '#176f2c' },
    red: { 300: '#f97583', 400: '#ea4a5a', 500: '#d73a49', 600: '#cb2431', 700: '#b31d28' },
    amber: { 300: '#ffdf5d', 400: '#d29922', 500: '#b08800', 600: '#9a6700', 700: '#735c0f' } } } }, plugins: [] }), autoprefixer()] } },
  resolve: { alias: { path: 'path-browserify' } },
  build: { outDir: fileURLToPath(new URL('../../dist-tools', import.meta.url)), emptyOutDir: true, chunkSizeWarningLimit: 12000 }
});
