import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Build of the hosted viewer page alone (viewer.html → dist-viewer/): no local API and no Python, unlike vite.config.js.
//   npx vite build --config vite.viewer.config.js
// Relative paths (base './') so it works under https://<user>.github.io/<repo>/. The host serves viewer.html as
// index.html (.github/workflows/viewer-pages.yml renames it).
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist-viewer',
    emptyOutDir: true,
    rollupOptions: { input: fileURLToPath(new URL('./viewer.html', import.meta.url)) },
  },
})
