import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import tailwindcss from '@tailwindcss/vite';
import { fileURLToPath } from 'node:url';

// The built app lands in sijil/web/dist, which the Python server serves at /
// (and PyInstaller bundles with the rest of sijil/web). `npm run dev` serves
// it from Vite instead, against a running `main.py --no-window --port 8781`.
const API = process.env.SIJIL_API || 'http://127.0.0.1:8781';

export default defineConfig({
  plugins: [svelte(), tailwindcss()],
  base: '/app/',
  resolve: { alias: { $lib: fileURLToPath(new URL('./src/lib', import.meta.url)) } },
  build: {
    outDir: '../sijil/web/dist',
    emptyOutDir: true,
    // One window, one machine: a single bundle loads faster from disk than
    // a fan of chunks, and there is no network to save.
    chunkSizeWarningLimit: 4000,
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': API },
  },
});
