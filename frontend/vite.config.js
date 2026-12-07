import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// KampongWatch frontend — migrated from a no-build (Babel-standalone) setup.
export default defineConfig({
  plugins: [react()],
  server: {
    open: true,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
});
