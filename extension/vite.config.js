import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { crx } from '@crxjs/vite-plugin';
import manifest from './manifest.json';

// KampongWatch Chrome extension (MV3) — React + Vite via CRXJS.
export default defineConfig({
  // Relative asset URLs so the popup and service worker load correctly when unpacked in Chrome.
  base: '',
  plugins: [react(), crx({ manifest })],
});
