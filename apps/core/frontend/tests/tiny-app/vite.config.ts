/**
 * Builds the tiny app's page, page.js and page.css, whose page server gives each app its own HTML around them
 * (apps/core/backend/tests/support/tiny_site.py). Nothing of it is in Core's own page or in an image.
 */

import { resolve } from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { librariesAsTheyStand } from 'pilot-ui/libraries';
import { defineConfig } from 'vite';

const FRONTEND = resolve(import.meta.dirname, '../..');

export default defineConfig({
  root: import.meta.dirname,
  base: './',
  plugins: [tailwindcss(), react(), librariesAsTheyStand(FRONTEND)],
  build: {
    outDir: resolve(FRONTEND, 'node_modules/.tmp/tiny-app'),
    // The same two files each time, which another suite may be serving.
    emptyOutDir: false,
    // The page awaits the shell before anything else.
    target: 'esnext',
    rollupOptions: {
      input: resolve(import.meta.dirname, 'main.tsx'),
      output: { entryFileNames: 'page.js', assetFileNames: 'page[extname]' },
    },
  },
});
