import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev: `npm run dev` serves on :5173 and proxies /api to the Spring backend on :8080.
// Build: output goes into the backend's static folder, so `mvn spring-boot:run` serves the
// portal at http://localhost:8080 with no separate frontend server.
export default defineConfig({
  plugins: [react()],
  base: './',
  server: {
    port: 5173,
    proxy: { '/api': 'http://localhost:8080', '/actuator': 'http://localhost:8080' },
  },
  build: {
    outDir: '../backend/src/main/resources/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 800,
  },
});
