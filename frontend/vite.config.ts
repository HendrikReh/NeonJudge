import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const frontendPort = Number(env.VITE_PORT || 5173);
  const backendPort = env.VITE_BACKEND_PORT || '8001';
  const apiTarget = env.VITE_API_TARGET || `http://127.0.0.1:${backendPort}`;

  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: frontendPort,
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },
  };
});
