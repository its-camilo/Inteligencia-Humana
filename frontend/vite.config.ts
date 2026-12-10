import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath, URL } from 'node:url';

// En GitHub Pages el sitio vive en /<repositorio>/. El flujo de despliegue
// define VITE_BASE; en local queda en la raíz.
export default defineConfig({
  base: process.env.VITE_BASE ?? '/',
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // Los textos de ayuda y legales viven en ../docs y se importan tal cual.
  server: { port: 5173, fs: { allow: ['..'] } },
});
